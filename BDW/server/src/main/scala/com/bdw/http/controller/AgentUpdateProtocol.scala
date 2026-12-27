package com.bdw.http.controller

import com.bdw.config.ConfigUtil
import com.fasterxml.jackson.core.JsonToken
import com.fasterxml.jackson.databind.{DeserializationFeature, JsonNode, ObjectMapper}
import java.nio.ByteBuffer
import java.nio.charset.StandardCharsets.UTF_8
import java.nio.file.{Files, Paths}
import java.security.MessageDigest
import java.time.Instant
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.apache.commons.codec.binary.Hex
import scala.collection.JavaConverters._
import scala.util.control.NonFatal

private[controller] object AgentUpdateProtocol {
  val MaxRequestBytes = 4096
  val MacHeader = "X-BDW-MAC"
  val KeyFormat = "[0-9a-f]{64}"
  val Identifier = "[A-Za-z0-9._-]{1,100}"
  private val Version = "[A-Za-z0-9._+-]{1,255}"
  val TaskId = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
  private val Components = Set("bdw_client", "bdw_sch")
  private val RequiredFields = Set("agent_guid", "protocol", "platform", "arch", "running_version",
    "instances", "sent_at", "nonce")
  private val ReplyFields = Set("task_id", "agent_guid", "package_id", "from_version", "target_version", "state")
  private val json = new ObjectMapper()
    .enable(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY)
    .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)

  // Only a report may contain an array and a third nesting level. Bound nesting before building a JSON tree.
  def parse(raw: String, report: Boolean = false): JsonNode = {
    val parser = json.getFactory.createParser(raw)
    try {
      var depth = 0
      while (parser.nextToken() != null) {
        parser.getCurrentToken match {
          case JsonToken.START_OBJECT | JsonToken.START_ARRAY =>
            require(report || parser.getCurrentToken == JsonToken.START_OBJECT)
            depth += 1
            require(depth <= (if (report) 3 else 2))
          case JsonToken.END_OBJECT | JsonToken.END_ARRAY => depth -= 1
          case _ => ()
        }
      }
    } finally parser.close()
    val node = json.readTree(raw)
    require(node != null && node.isObject)
    node
  }

  def names(obj: JsonNode): Set[String] = obj.fieldNames().asScala.toSet
  def text(obj: JsonNode, field: String, pattern: String): String = {
    val value = obj.path(field)
    require(value.isTextual && value.textValue().matches(pattern))
    value.textValue()
  }

  final class Settings(val keys: Map[String, SecretKeySpec], val skewSeconds: Int)

  def settings(): Option[Settings] = try {
    ConfigUtil.getEnv("bdw.update.keys.file").filter(_.nonEmpty).map { path =>
      val skew = ConfigUtil.getInt("bdw.update.skew.seconds")
      require(skew >= 1 && skew <= 3600)
      val entries = parse(Files.readString(Paths.get(path), UTF_8))
      val keys = names(entries).map { agent =>
        require(agent.matches(Identifier))
        agent -> new SecretKeySpec(Hex.decodeHex(text(entries, agent, KeyFormat)), "HmacSHA256")
      }.toMap
      require(keys.nonEmpty && keys.values.toSet.size == keys.size)
      new Settings(keys, skew)
    }
  } catch {
    // Do not propagate file paths, JSON excerpts or key material into startup logs.
    case NonFatal(_) => throw new IllegalArgumentException("Invalid BDW update claim settings")
  }

  def sign(key: SecretKeySpec, prefix: String, body: Array[Byte]): Array[Byte] = {
    val mac = Mac.getInstance("HmacSHA256")
    mac.init(key)
    mac.update(prefix.getBytes(UTF_8))
    mac.doFinal(body)
  }

  final class Claim(val raw: String, request: JsonNode, key: SecretKeySpec, requestMac: String) {
    def reply(result: String): (Int, String, String) = {
      val envelope = parse(result)
      val status = envelope.path("status")
      require(status.isInt)
      val code = status.intValue()
      val body = code match {
        case 200 =>
          val item = envelope.path("body")
          require(names(envelope) == Set("status", "body") && names(item) == ReplyFields)
          val task = text(item, "task_id", TaskId)
          require(!request.has("task_id") || request.get("task_id").textValue() == task)
          require(item.get("agent_guid") == request.get("agent_guid"))
          require(item.get("from_version") == request.get("running_version"))
          text(item, "package_id", "[A-Za-z0-9._-]{1,64}")
          text(item, "target_version", "[A-Za-z0-9._-]{1,50}")
          text(item, "state", "claimed")
          json.writeValueAsString(item)
        case 204 | 409 =>
          require(names(envelope) == Set("status"))
          if (code == 204) "" else "{}"
        case _ => throw new IllegalStateException()
      }
      val bytes = body.getBytes(UTF_8)
      require(bytes.length <= 8192)
      val signature = sign(key, s"REPLY\n$requestMac\n$code\n", bytes)
      (code, body, Hex.encodeHexString(signature))
    }
  }

  // Invalid shape throws before JDBC. Failed authentication or freshness returns None.
  def verify(config: Settings, bytes: Array[Byte], header: Option[String]): Option[Claim] = {
    val raw = UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString
    val request = parse(raw)
    val fields = names(request)
    require(fields == RequiredFields || fields == RequiredFields + "task_id")
    val agent = text(request, "agent_guid", Identifier)
    val protocol = request.path("protocol")
    require(protocol.isInt && (protocol.intValue() == 1 || protocol.intValue() == 2))
    text(request, "platform", "linux")
    text(request, "arch", "x86_64")
    text(request, "running_version", Version)
    text(request, "nonce", "[0-9a-f]{32}")
    if (request.has("task_id")) text(request, "task_id", TaskId)
    val instances = request.path("instances")
    require(names(instances) == Components && Components.map(c => text(instances, c, Identifier)).size == Components.size)
    val sent = request.path("sent_at")
    require(sent.isIntegralNumber && sent.canConvertToLong)
    val now = Instant.now().getEpochSecond
    for {
      mac <- header if mac.matches(KeyFormat)
      key <- config.keys.get(agent)
      if MessageDigest.isEqual(sign(key, "POST\n/AgentUpdate/claim\n", bytes), Hex.decodeHex(mac))
      if sent.longValue() >= now - config.skewSeconds && sent.longValue() <= now + config.skewSeconds
    } yield new Claim(raw, request, key, mac)
  }
}
