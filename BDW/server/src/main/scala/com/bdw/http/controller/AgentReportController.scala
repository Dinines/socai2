package com.bdw.http.controller

import com.bdw.http.controller.AgentUpdateProtocol._
import com.bdw.storage.postgres.AgentUpdateRepository
import java.nio.ByteBuffer
import java.nio.charset.StandardCharsets.UTF_8
import java.security.MessageDigest
import java.time.Instant
import javax.crypto.spec.SecretKeySpec
import org.apache.commons.codec.binary.Hex
import scala.collection.JavaConverters._
import zio.ZIO
import zio.http._

private[controller] object AgentReportController {
  private val Fields = Set("agent_guid", "sent_at", "nonce", "seq", "stage", "package_id",
    "running_version", "components", "error_code")
  private val ComponentFields = Set("name", "build_id", "instance_id", "ready")
  private val ShortId = "[A-Za-z0-9._-]{1,64}"
  private val Version = "[A-Za-z0-9._+-]{1,255}"

  def apply(config: Settings): Routes[Any, Nothing] =
    Routes(Method.POST / Root / "AgentUpdate" / string("task_id") / "report" ->
      handler { (task: String, request: Request) =>
        request.body.asStream.take(MaxRequestBytes + 1L).runCollect.flatMap { bytes =>
          ZIO.attempt(verifyReport(config, task, request, bytes.toArray)).flatMap {
            case None => ZIO.succeed(Response.status(Status.Forbidden))
            case Some(report) =>
              ZIO.attemptBlocking {
                report.reply(AgentUpdateRepository.recordUpdate(task, report.raw, config.skewSeconds))
              }.catchAll { error =>
                ReportHandler.logFailure("AgentUpdate/report", error)
                ZIO.succeed(Response.status(Status.InternalServerError))
              }
          }
        }.catchAll(_ => ZIO.succeed(Response.status(Status.BadRequest)))
      })

  private def verifyReport(config: Settings, task: String, request: Request,
                           bytes: Array[Byte]): Option[Report] = {
    val path = s"/AgentUpdate/$task/report"
    require(task.matches(TaskId) && request.path.encode == path)
    require(request.url.queryParams.isEmpty && request.url.fragment.isEmpty)
    require(bytes.length <= MaxRequestBytes)
    val raw = UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString
    val item = parse(raw, report = true)
    require(names(item) == Fields)
    val agent = text(item, "agent_guid", Identifier)
    text(item, "nonce", "[0-9a-f]{32}")
    val sent = item.path("sent_at")
    val seq = item.path("seq")
    require(sent.isIntegralNumber && sent.canConvertToLong && seq.isInt && seq.intValue() > 0)
    val stage = text(item, "stage", ShortId)
    text(item, "package_id", ShortId)
    text(item, "running_version", s"($Version)?")
    text(item, "error_code", s"($ShortId)?")
    val components = item.path("components")
    require(components.isArray)
    components.elements().asScala.foreach { component =>
      require(names(component) == ComponentFields && component.path("ready").isBoolean)
      text(component, "name", ShortId)
      text(component, "build_id", Version)
      text(component, "instance_id", Identifier)
    }
    val signatures = request.headers.iterator.filter(_.headerName.equalsIgnoreCase(MacHeader))
      .map(_.renderedValue).toList
    val now = Instant.now().getEpochSecond
    for {
      mac <- signatures.headOption if signatures.size == 1 && mac.matches(KeyFormat)
      key <- config.keys.get(agent)
      if MessageDigest.isEqual(sign(key, s"POST\n$path\n", bytes), Hex.decodeHex(mac))
      if sent.longValue() >= now - config.skewSeconds && sent.longValue() <= now + config.skewSeconds
    } yield new Report(raw, task, seq.intValue(), stage, key, mac)
  }

  private final class Report(val raw: String, task: String, seq: Int, stage: String,
                             key: SecretKeySpec, requestMac: String) {
    def reply(result: String): Response = {
      val envelope = parse(result)
      require(envelope.path("status").isInt)
      val code = envelope.get("status").intValue()
      val body = code match {
        case 200 =>
          val item = envelope.path("body")
          require(names(envelope) == Set("status", "body"))
          require(names(item) == Set("task_id", "accepted_seq", "state"))
          require(text(item, "task_id", TaskId) == task && text(item, "state", ShortId) == stage)
          require(item.path("accepted_seq").isInt && item.get("accepted_seq").intValue() == seq)
          item.toString
        case 409 =>
          require(names(envelope) == Set("status"))
          "{}"
        case _ => throw new IllegalStateException()
      }
      val replyMac = sign(key, s"REPLY\n$requestMac\n$code\n", body.getBytes(UTF_8))
      Response.json(body).status(Status.fromInt(code)).addHeader(MacHeader, Hex.encodeHexString(replyMac))
    }
  }
}
