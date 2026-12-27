package com.bdw.storage.redis

import com.bdw.pool.redis.Sedis
import scala.collection.mutable

private[bdw] final class FolderBaselineStore(baselineHost: String, basePath: String, agentGuid: String) {
  private val sedis = new Sedis()
  private val baselineHash = baselineHost + ":" + basePath + "_hset"
  private val baselineSet = baselineHost + ":" + basePath + "_set"
  private val currentSet = agentGuid + ":" + baselineSet + "_curr"

  def isEmpty: Boolean = sedis.hlen(baselineHash) == 0L

  def saveBaseline(entries: Iterator[(String, String)]): Unit = {
    val digests = mutable.Map.empty[String, String]
    val members = mutable.Set.empty[String]
    for ((path, digest) <- entries) {
      digests(path) = digest
      members.add(digest + "_" + path)
      if (digests.size >= 100) {
        sedis.hmset(baselineHash, digests.toMap)
        digests.clear()
      }
      if (members.size >= 100) {
        sedis.sMAdd(baselineSet, members.toSeq)
        members.clear()
      }
    }
    sedis.hmset(baselineHash, digests.toMap)
    sedis.sMAdd(baselineSet, members.toSeq)
  }

  def saveCurrent(entries: Iterator[(String, String)]): Unit = {
    val members = mutable.Set.empty[String]
    for ((path, digest) <- entries) {
      members.add(digest + "_" + path)
      if (members.size >= 100) {
        sedis.sMAdd(currentSet, members.toSeq)
        members.clear()
      }
    }
    sedis.sMAdd(currentSet, members.toSeq)
  }

  def currentOnly(): scala.collection.Set[String] = sedis.sCompare(currentSet, baselineSet)

  def baselineOnly(): scala.collection.Set[String] = sedis.sCompare(baselineSet, currentSet)

  def previousDigest(path: String): String =
    if (sedis.hexist(baselineHash, path)) sedis.hget(baselineHash, path) else ""

  def clearCurrent(): Unit = {
    sedis.del(currentSet)
  }
}
