package com.bdw.storage.postgres

import bdw_report.bdw_report.{AgentStatus, BdwStatus}
import java.sql.{Connection, Types}
import java.util.UUID

private[bdw] object HeartbeatRepository {
  def insert(connection: Connection, agentStatus: BdwStatus, processes: Iterator[Option[AgentStatus]]): Boolean = {
    val insertSQL = "insert into agent_heartbeat (uuid, agent_guid, timestamp," +
      "cle_pid, cle_comm, cle_state, cle_start_time,cle_rss, cle_detail, " +
      "daemon_pid, daemon_comm, daemon_state, daemon_start_time, daemon_rss, daemon_detail," +
      "sch_pid, sch_comm, sch_state, sch_start_time, sch_rss, sch_detail)" +
      "values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?);"
    val statement = connection.prepareStatement(insertSQL)
    statement.setString(1, UUID.randomUUID().toString)
    statement.setString(2, agentStatus.agentGuid)
    statement.setLong(3, agentStatus.time)

    try {
      processes.zip(Iterator(4, 10, 16)).foreach { case (process, base) =>
        process match {
          case Some(elem) =>
            statement.setLong(base, elem.pid)
            statement.setString(base + 1, elem.name)
            statement.setString(base + 2, elem.status)
            statement.setString(base + 3, elem.startAt)
            statement.setLong(base + 4, elem.memory)
            statement.setString(base + 5, elem.detail)
          case None =>
            statement.setNull(base, Types.BIGINT)
            statement.setNull(base + 1, Types.VARCHAR)
            statement.setNull(base + 2, Types.VARCHAR)
            statement.setNull(base + 3, Types.VARCHAR)
            statement.setNull(base + 4, Types.BIGINT)
            statement.setNull(base + 5, Types.VARCHAR)
        }
      }
      statement.executeUpdate() == 1
    } finally statement.close()
  }
}
