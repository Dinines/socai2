package com.bdw.application

import bdw_report.bdw_report.FolderInfoResp
import com.bdw.storage.redis.FolderBaselineStore
import scala.collection.mutable

private[application] object FolderComparison {
  def compare[A](req: FolderInfoResp, makeFile: (String, String, String) => A): Map[String, A] = {
    val basePath = req.monitorPath
    val baselineHost = if (req.hostStatus == "suspicious") req.baseHostId else req.agentGuid
    val store = new FolderBaselineStore(baselineHost, basePath, req.agentGuid)
    val changes = mutable.Map.empty[String, A]

    def entries: Iterator[(String, String)] = req.info.iterator.map { entry =>
      val path = entry.filePath.stripPrefix(basePath) + "/" + entry.fileName
      path -> entry.md5.getOrElse("empty")
    }

    if (store.isEmpty && req.hostStatus == "suspicious") {
      ()
    } else if (store.isEmpty && req.hostStatus != "suspicious") {
      store.saveBaseline(entries)
    } else {
      store.saveCurrent(entries)
      val currentOnly = store.currentOnly()
      val baselineOnly = store.baselineOnly()

      for (item <- currentOnly) {
        val parts = item.split("_", 2)
        val md5 = parts.head
        val path = parts.tail.head
        val oldMd5 = store.previousDigest(path)
        val fullPath = basePath + path
        changes(fullPath) = makeFile(fullPath, md5, oldMd5)
      }
      for (item <- baselineOnly) {
        val parts = item.split("_", 2)
        val md5 = parts.head
        val path = parts.tail.head
        val fullPath = basePath + path
        if (!changes.contains(fullPath)) {
          changes(fullPath) = makeFile(fullPath, "", md5)
        }
      }
      store.clearCurrent()
    }
    changes.toMap
  }
}
