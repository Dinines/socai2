package com.bdw.application

import bdw_report.bdw_report.BdwStatus
import com.bdw.storage.postgres.HeartbeatRepository
import java.sql.Connection

trait Heartbeats extends ProbeContext {
  def addMonitorStatus(connection: Connection, agentStatus: BdwStatus): Boolean = {
    val processes = Iterator("bdw_client", "bdw_daemon", "bdw_sch").map { name =>
      agentStatus.status.reverseIterator.find(_.name.contains(name))
    }
    HeartbeatRepository.insert(connection, agentStatus, processes)
  }
}
