package com.bdw.storage.postgres

import bdw_report.bdw_report.NetworkTrafficInfoResp
import java.sql.Connection

private[bdw] object ScheduledReportRepository {
  def insertScheduleRawInfo(connection: Connection, category: String, inv_uuid: String, agent_guid: String, resp: String): Unit = {
    val insertSQL = """insert into "0531_inv_task_all"(uuid, category, agent_guid, status, created_timestamp, completed_timestamp, source, raw_res) values (?,?,?,?,?,?,?,?)"""
    val statement = connection.prepareStatement(insertSQL)
    statement.setString(1, inv_uuid)
    statement.setString(2, category)
    statement.setString(3, agent_guid)
    statement.setString(4, "finished")
    statement.setLong(5, System.currentTimeMillis())
    statement.setLong(6, System.currentTimeMillis())

    statement.setString(7, "schedule")
    statement.setString(8, resp)
    statement.addBatch()
    statement.executeBatch()
    statement.close()
  }

  def insertNetworkTraffic(connection: Connection, req: NetworkTrafficInfoResp): Unit = {
    // The caller commits the whole report, including the empty no-op, as one unit.
    if (req.info.nonEmpty) {
      val insertSQL = """insert into "0514_device_traffic"(agent_guid, adapter_name, tx, rx,timestamp) values (?,?,?,?,?)"""
      val statement = connection.prepareStatement(insertSQL)
      try {
        req.info.foreach { info =>
          statement.setString(1, req.agentGuid)
          statement.setString(2, info.name)
          statement.setLong(3, info.tx)
          statement.setLong(4, info.rx)
          statement.setLong(5, System.currentTimeMillis())
          if (statement.executeUpdate() != 1)
            throw new java.sql.SQLException("Traffic insert did not affect one row")
        }
      } finally statement.close()
    }
  }
}
