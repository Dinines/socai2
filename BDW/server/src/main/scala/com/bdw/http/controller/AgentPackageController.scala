package com.bdw.http.controller

import com.bdw.config.ConfigUtil
import com.bdw.http.controller.AgentUpdateProtocol._
import com.bdw.storage.postgres.AgentPackageRepository
import java.nio.charset.StandardCharsets.{US_ASCII, UTF_8}
import java.nio.file.{Path => FilePath, Paths}
import java.security.MessageDigest
import java.time.Instant
import org.apache.commons.codec.binary.Hex
import zio.ZIO
import zio.http._
import zio.stream.ZStream

private[controller] object AgentPackageController {
  private val Fields = Set("manifest", "signature", "until", "sha256", "size")
  private final case class Approval(digest: String, size: Long, until: Long,
                                    manifest: String, signature: String, mac: String)

  def apply(settings: Settings): Routes[Any, Nothing] =
    ConfigUtil.getEnv("bdw.update.package.root").filter(_.nonEmpty) match {
      case None => Routes.empty
      case Some(directory) =>
        val root = Paths.get(directory)
        require(root.isAbsolute && root.getNameCount > 0 && root.normalize() == root,
          "Invalid BDW package root")
        Routes(Method.GET / Root / "AgentUpdate" / string("task_id") / "package" ->
          handler { (task: String, request: Request) =>
            request.body.asStream.take(1).runCollect.flatMap { bytes =>
              ZIO.attemptBlocking {
                require(bytes.isEmpty)
                authorize(settings, task, request)
              }.flatMap(serve(root, _))
            }.catchAll(_ => ZIO.succeed(Response.status(Status.Forbidden)))
          })
    }

  private def authorize(settings: Settings, task: String, request: Request): Approval = {
    val path = s"/AgentUpdate/$task/package"
    require(task.matches(TaskId) && request.path.encode == path)
    require(request.url.queryParams.isEmpty && request.url.fragment.isEmpty)
    val headers = request.headers.iterator.toList
    def values(name: String) = headers.filter(_.headerName.equalsIgnoreCase(name)).map(_.renderedValue)
    def single(name: String, pattern: String): String = {
      val all = values(name)
      require(all.size == 1 && all.head.matches(pattern))
      all.head
    }
    require(values("Range").isEmpty && values("remoteUrl").isEmpty)
    val agent = single("X-BDW-Agent", Identifier)
    val time = single("X-BDW-Time", "[1-9][0-9]{0,18}").toLong
    val nonce = single("X-BDW-Nonce", "[0-9a-f]{32}")
    val mac = single(MacHeader, KeyFormat)
    val key = settings.keys(agent)
    val expected = sign(key, s"GET\n$path\n$agent\n$time\n$nonce", Array.emptyByteArray)
    require(MessageDigest.isEqual(expected, Hex.decodeHex(mac)))
    val now = Instant.now().getEpochSecond
    require(time >= now - settings.skewSeconds && time <= now + settings.skewSeconds)

    val result = AgentPackageRepository.open(agent, task, time, nonce, settings.skewSeconds)
    require(result.isDefined)
    val row = parse(result.get)
    require(names(row) == Fields)
    def positive(field: String): Long = {
      val value = row.path(field)
      require(value.isIntegralNumber && value.canConvertToLong && value.longValue() > 0)
      value.longValue()
    }
    val digest = text(row, "sha256", KeyFormat)
    val size = positive("size")
    val until = positive("until")
    require(until > Instant.now().getEpochSecond)
    val signature = text(row, "signature", "[0-9a-f]{128}")
    val raw = row.path("manifest")
    require(raw.isTextual && raw.textValue().nonEmpty && raw.textValue().length <= 2048 &&
      US_ASCII.newEncoder().canEncode(raw.textValue()))
    val manifest = Hex.encodeHexString(raw.textValue().getBytes(UTF_8))
    val reply = sign(key, s"PACKAGE\n$mac\n$until\n$manifest\n$signature", Array.emptyByteArray)
    Approval(digest, size, until, manifest, signature, Hex.encodeHexString(reply))
  }

  private def serve(root: FilePath, approval: Approval): zio.Task[Response] = ZIO.uninterruptible {
    ZIO.attemptBlocking(AgentPackageFile.verified(root, approval.digest, approval.size)).flatMap { input =>
      val close = ZIO.attemptBlocking(input.close()).ignore
      // The request fiber also owns cleanup if disconnected before the body starts.
      ZIO.never.interruptible.ensuring(close).fork *> ZIO.attempt {
        require(approval.until > Instant.now().getEpochSecond)
        val bytes = ZStream.fromInputStream(input).take(approval.size).ensuring(close)
        Response(body = Body.fromStream(bytes, approval.size))
          .addHeader("Content-Type", "application/octet-stream")
          .addHeader("Cache-Control", "no-store")
          .addHeader("X-BDW-Manifest", approval.manifest)
          .addHeader("X-BDW-Signature", approval.signature)
          .addHeader("X-BDW-Until", approval.until.toString)
          .addHeader(MacHeader, approval.mac)
      }.onError(_ => close)
    }
  }
}
