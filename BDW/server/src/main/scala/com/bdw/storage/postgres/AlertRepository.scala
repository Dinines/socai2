package com.bdw.storage.postgres

import bdw_report.bdw_report.DetectionSource
import java.sql.{Connection, SQLException, Types}
import java.util.UUID

private[bdw] trait AlertRepository {
  protected final def withIncidentTransaction(connection: Connection, agentGuid: String)(persist: => Unit): Unit = {
    val ownsTransaction = connection.getAutoCommit
    if (ownsTransaction) connection.setAutoCommit(false)
    val savepoint = if (ownsTransaction) None else Some(connection.setSavepoint())
    try {
      val lock = connection.prepareStatement("SELECT pg_advisory_xact_lock(hashtext('bdw:incident'), hashtext(?))")
      try {
        lock.setString(1, agentGuid)
        lock.execute()
      } finally lock.close()

      persist
      if (ownsTransaction) connection.commit()
      else savepoint.foreach(point => connection.releaseSavepoint(point))
    } catch {
      case error: Throwable =>
        if (ownsTransaction) {
          connection.rollback()
          connection.setAutoCommit(true)
        } else {
          savepoint.foreach { point =>
            connection.rollback(point)
            connection.releaseSavepoint(point)
          }
        }
        throw error
    }
    if (ownsTransaction) connection.setAutoCommit(true)
  }

  protected final def requireIncident(connection: Connection, incidentGuid: String): Unit = {
    val statement = connection.prepareStatement("SELECT 1 FROM incident WHERE incident_uuid = ?")
    try {
      statement.setString(1, incidentGuid)
      val result = statement.executeQuery()
      try {
        if (!result.next()) throw new SQLException("Incident mapping refers to a missing incident")
      } finally result.close()
    } finally statement.close()
  }

  def insertAlertTable(connection: Connection, uuid: String, agent_guid: String, timestamp: Long, detection_timestamp: Long, src_port: Option[Int], dst_port: Option[Int],
                       src_address: Option[String], dst_address: Option[String], folder_path: Option[String], file_name: Option[String],
                       md5: Option[String], protocol: Option[Int], ioc: Option[String], detection_source: DetectionSource, category: Int,
                       incident_uuid: String, alert_level: String, detail: Option[String], command: Option[String], process_name: Option[String], inv_id: Option[String]) = {

    val insertSQL = "insert into alert(uuid, agent_guid, timestamp, detection_timestamp, src_port, dst_port, src_address, dst_address,folder_path,file_name,md5,protocol,ioc," +
      "detection_source,category,incident_uuid,alert_level,detail,command,process_name,inv_id) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
    val statement = connection.prepareStatement(insertSQL)
    try {
      statement.setString(1, uuid)
      statement.setString(2, agent_guid)
      statement.setLong(3, timestamp)
      statement.setLong(4, detection_timestamp)
      src_port match {
        case Some(value) => statement.setInt(5, value)
        case None => statement.setNull(5, Types.INTEGER)
      }
      dst_port match {
        case Some(value) => statement.setInt(6, value)
        case None => statement.setNull(6, Types.INTEGER)
      }
      src_address match {
        case Some(value) => statement.setString(7, value)
        case None => statement.setNull(7, Types.VARCHAR)
      }
      dst_address match {
        case Some(value) => statement.setString(8, value)
        case None => statement.setNull(8, Types.VARCHAR)
      }
      folder_path match {
        case Some(value) => statement.setString(9, value)
        case None => statement.setNull(9, Types.VARCHAR)
      }
      file_name match {
        case Some(value) => statement.setString(10, value)
        case None => statement.setNull(10, Types.VARCHAR)
      }
      md5 match {
        case Some(value) => statement.setString(11, value)
        case None => statement.setNull(11, Types.VARCHAR)
      }
      protocol match {
        case Some(value) => statement.setInt(12, value)
        case None => statement.setNull(12, Types.INTEGER)
      }
      ioc match {
        case Some(value) => statement.setString(13, value)
        case None => statement.setNull(13, Types.VARCHAR)
      }

      statement.setString(14, detection_source.toString())

      statement.setInt(15, category)
      statement.setString(16, incident_uuid)
      statement.setString(17, alert_level)
      detail match {
        case Some(value) => statement.setString(18, value)
        case None => statement.setNull(18, Types.VARCHAR)
      }

      command match {
        case Some(value) => statement.setString(19, value)
        case None => statement.setNull(19, Types.VARCHAR)
      }
      process_name match {
        case Some(value) => statement.setString(20, value)
        case None => statement.setNull(20, Types.VARCHAR)
      }
      inv_id match {
        case Some(value) => statement.setString(21, value)
        case None => statement.setNull(21, Types.VARCHAR)
      }

      if (statement.executeUpdate() != 1) throw new SQLException("Alert insert did not affect one row")
    } finally statement.close()
  }

  def insertInvestigationFromAlert(connection: Connection, alertGuid: String, agentGuid: String, category: String) = {

    val insertSQL = """insert into "0531_inv_task_all"(uuid, category, agent_guid, status, created_timestamp, source, alert_ids) values (?,?,?,?,?,?,?)"""
    val statement = connection.prepareStatement(insertSQL)
    try {
      statement.setString(1, UUID.randomUUID().toString)
      statement.setString(2, category)
      statement.setString(3, agentGuid)
      statement.setString(4, "created")
      statement.setLong(5, System.currentTimeMillis())
      statement.setString(6, "alert")
      statement.setString(7, alertGuid)
      if (statement.executeUpdate() != 1) throw new SQLException("Alert task insert did not affect one row")
    } finally statement.close()
  }

  def insertIncidentID(connection: Connection, incidentGuid: String, first_detection_ts: Long, last_detection_ts: Long,
                       first_alert_ts: Long, last_alert_ts: Long) = {

    val insertSQL = "insert into incident(incident_uuid, first_detected_at, last_detected_at, first_alert_at, last_alert_at) values (?,?,?,?,?)"
    val statement = connection.prepareStatement(insertSQL)
    try {
      statement.setString(1, incidentGuid)
      statement.setLong(2, first_detection_ts)
      statement.setLong(3, last_detection_ts)
      statement.setLong(4, first_alert_ts)
      statement.setLong(5, last_alert_ts)

      if (statement.executeUpdate() != 1) throw new SQLException("Incident insert did not affect one row")
    } finally statement.close()
  }

  def updateIncidentIDTs(connection: Connection, incidentGuid: String, last_detection_ts: Long,
                         last_alert_ts: Long) = {

    val updateSQL =
      s"""
         |update incident set last_detected_at= ?, last_alert_at= ?, is_deleted= 0 where incident_uuid = ?
         |""".stripMargin
    val statement = connection.prepareStatement(updateSQL)
    try {
      statement.setLong(1, last_detection_ts)
      statement.setLong(2, last_alert_ts)
      statement.setString(3, incidentGuid)

      if (statement.executeUpdate() != 1) throw new SQLException("Incident update did not affect one row")
    } finally statement.close()
  }

  def deleteIncidentID(connection: Connection, incidentGuid: String) = {

    val updateSQL =
      s"""
         |delete from incident where incident_uuid = ?
         |""".stripMargin
    val statement = connection.prepareStatement(updateSQL)
    try {
      statement.setString(1, incidentGuid)

      statement.addBatch()
      statement.executeBatch()
    } finally statement.close()
  }

  def updateMySQLIncidentID(connection: Connection, oldIncidentID: String, newIncidentID: String) = {
    val updateSQL =
      s"""
         |update alert set incident_uuid= ? where incident_uuid = ?
         |""".stripMargin
    val statement = connection.prepareStatement(updateSQL)
    try {
      statement.setString(1, newIncidentID)
      statement.setString(2, oldIncidentID)
      statement.addBatch()
      statement.executeBatch()
    } finally statement.close()
  }
}
