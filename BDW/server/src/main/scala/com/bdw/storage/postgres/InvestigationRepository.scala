package com.bdw.storage.postgres

import bdw_report.bdw_report.{ClientInvResultResp, InvCommand, InvestigationCategory}
import java.sql.Connection
import java.util.UUID
import scala.collection.mutable.ArrayBuffer

private[bdw] object InvestigationRepository {
  def getClientInvTasks(connection: Connection, uuid: String, agentGuid: String): Array[InvCommand] = {
    require(!connection.getAutoCommit)
    val sql =
      """SELECT t.category, t.uuid, t.para, m.base_64_command
        |FROM "0531_inv_task_all" t
        |LEFT JOIN "0511_investigation_module" m ON t.category = m.name
        |WHERE t.status = 'created' AND t.agent_guid = ? AND t.source <> 'schedule'
        |LIMIT 50 FOR UPDATE OF t SKIP LOCKED""".stripMargin
    val statement = connection.prepareStatement(sql)
    try {
      statement.setString(1, agentGuid)
      val rows = statement.executeQuery()
      try {
        val commands = ArrayBuffer.empty[InvCommand]
        while (rows.next()) {
          commands += InvCommand.of(
            InvestigationCategory.fromName(rows.getString("category")).getOrElse(InvestigationCategory.Udf),
            rows.getString("uuid"),
            rows.getString("para"),
            Option(rows.getString("base_64_command")).getOrElse(""))
        }
        commands.toArray
      } finally rows.close()
    } finally statement.close()
  }

  def updateInvStatus(connection: Connection, tasks: Seq[InvCommand]): Unit = {
    require(!connection.getAutoCommit)
    val sql = """UPDATE "0531_inv_task_all" SET status = 'processing' WHERE uuid = ? AND status = 'created'"""
    val statement = connection.prepareStatement(sql)
    try {
      for (task <- tasks) {
        statement.setString(1, task.invUuid)
        statement.addBatch()
      }
      val counts = statement.executeBatch()
      require(counts.length == tasks.length && counts.forall(_ == 1))
    } finally statement.close()
  }

  private val pending =
    """uuid = ? AND agent_guid = ? AND category = ? AND status = 'processing' AND source <> 'schedule'"""

  private def bindTask(statement: java.sql.PreparedStatement, start: Int, request: ClientInvResultResp): Unit = {
    statement.setString(start, request.invUuid)
    statement.setString(start + 1, request.agentGuid)
    statement.setString(start + 2, request.category.name)
  }

  def lockProcessing(connection: Connection, request: ClientInvResultResp): Unit = {
    require(!connection.getAutoCommit)
    require(request.invUuid.trim.nonEmpty && request.agentGuid.trim.nonEmpty)
    require(request.category.value > 0 && !request.category.isUnrecognized)
    val statement = connection.prepareStatement(
      s"""SELECT 1 FROM "0531_inv_task_all" WHERE $pending FOR UPDATE""")
    try {
      bindTask(statement, 1, request)
      val rows = statement.executeQuery()
      try require(rows.next()) finally rows.close()
    } finally statement.close()
  }

  def insertAlert(connection: Connection, inv_id: String, agent_guid: String, cate: Int,
                  renderDetail: => String): String = {
    val alert_ids = UUID.randomUUID().toString

    val detail = renderDetail
    val insertSQL =
      s"""
         |insert into alert (uuid,agent_guid,timestamp,detection_timestamp,detection_source,category, incident_uuid, alert_level, detail,inv_id) values(?,?,?,?,?,?,?,?,?,?)
         |""".stripMargin
    val statement = connection.prepareStatement(insertSQL)
    try {
      statement.setString(1, alert_ids)
      statement.setString(2, agent_guid)
      statement.setLong(3, System.currentTimeMillis())
      statement.setLong(4, System.currentTimeMillis())
      statement.setString(5, "Investigation")
      statement.setInt(6, cate)
      statement.setString(7, alert_ids)
      statement.setString(8, "compromised")
      statement.setString(9, detail)
      statement.setString(10, inv_id)
      require(statement.executeUpdate() == 1)
    } finally statement.close()

    alert_ids
  }

  def finishWithAlert(connection: Connection, request: ClientInvResultResp, nowTimestamp: Long,
                      alertRaw: String, ids: String): Unit = {
    val sql =
      s"""UPDATE "0531_inv_task_all" SET status = 'finished', completed_timestamp = ?,
         |raw_res = ?, alert_res = ?, alert_ids = ? WHERE $pending""".stripMargin
    val statement = connection.prepareStatement(sql)
    try {
      statement.setLong(1, nowTimestamp)
      statement.setString(2, request.resultRaw)
      statement.setString(3, alertRaw)
      statement.setString(4, ids)
      bindTask(statement, 5, request)
      require(statement.executeUpdate() == 1)
    } finally statement.close()
  }

  def finishWithoutAlert(connection: Connection, request: ClientInvResultResp, nowTimestamp: Long): Unit = {
    val sql =
      s"""UPDATE "0531_inv_task_all" SET status = 'finished',
         |completed_timestamp = ?, raw_res = ? WHERE $pending""".stripMargin
    val statement = connection.prepareStatement(sql)
    try {
      statement.setLong(1, nowTimestamp)
      statement.setString(2, request.resultRaw)
      bindTask(statement, 3, request)
      require(statement.executeUpdate() == 1)
    } finally statement.close()
  }
}
