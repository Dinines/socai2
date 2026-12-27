package com.bdw.storage.postgres

import bdw_report.bdw_report.AgentOnBoardRequest
import java.sql.{Connection, SQLException}

private[bdw] object DeviceRepository {
  final case class LicenseRow(expiry: Long, capacity: Long, consumption: Long)

  // None is an unknown probe. Some("") is a registered probe without a version.
  def registeredVersion(connection: Connection, guid: String): Option[String] = {
    val statement = connection.prepareStatement(
      """SELECT coalesce(agent_version, '') FROM "0508_device" WHERE agent_guid=? FOR UPDATE""")
    try {
      statement.setString(1, guid)
      val rows = statement.executeQuery()
      try if (rows.next()) Some(rows.getString(1)) else None
      finally rows.close()
    } finally statement.close()
  }

  def withRegistrationTransaction[A](connection: Connection)(register: => A): A =
    withTransaction(connection)(register)

  def withTransaction[A](connection: Connection)(write: => A): A = {
    val own = connection.getAutoCommit
    if (own) connection.setAutoCommit(false)
    val savepoint = if (own) None else Some(connection.setSavepoint())
    val result = try {
      val response = write
      if (own) connection.commit()
      else savepoint.foreach(point => connection.releaseSavepoint(point))
      response
    } catch {
      case error: Throwable =>
        // Never switch back to autocommit until rollback has succeeded.
        try {
          if (own) {
            connection.rollback()
            connection.setAutoCommit(true)
          } else savepoint.foreach { point =>
            connection.rollback(point)
            connection.releaseSavepoint(point)
          }
        } catch {
          case rollbackError: Throwable => error.addSuppressed(rollbackError)
        }
        throw error
    }
    if (own) connection.setAutoCommit(true)
    result
  }

  def readLicense(connection: Connection, licenseGuid: String): Option[LicenseRow] = {
    val statement = connection.prepareStatement(
      """SELECT unvalid_timestamp, license_capacity, license_consumption
         |FROM "0508_license_management"
         |WHERE license_guid=? AND unvalid_timestamp IS NOT NULL
         |  AND license_capacity>0 AND license_consumption BETWEEN 0 AND license_capacity
         |FOR UPDATE""".stripMargin)
    try {
      statement.setString(1, licenseGuid)
      val rows = statement.executeQuery()
      try if (rows.next()) Some(LicenseRow(rows.getLong(1), rows.getLong(2), rows.getLong(3))) else None
      finally rows.close()
    } finally statement.close()
  }

  def hasAllocation(connection: Connection, req: AgentOnBoardRequest): Boolean = {
    val statement = connection.prepareStatement(
      """SELECT 1 FROM agent_license_binding
         |WHERE agent_guid=? AND license_guid=? AND revoked_at IS NULL FOR UPDATE""".stripMargin)
    try {
      statement.setString(1, req.agentGuid)
      statement.setString(2, req.licenseGuid)
      val rows = statement.executeQuery()
      try rows.next() finally rows.close()
    } finally statement.close()
  }

  def updateClientOnlineStatus(connection: Connection, agent_guid: String): Int = {
    val updateSQL =
      s"""
         |update "0508_device" set last_online_timestamp= ? where agent_guid = ?
         |""".stripMargin
    val statement = connection.prepareStatement(updateSQL)

    try {
      statement.setLong(1, System.currentTimeMillis())
      statement.setString(2, agent_guid)
      statement.executeUpdate()
    } finally statement.close()
  }

  def updateAgentDeviceInfo(connection: Connection, req: AgentOnBoardRequest,
                            registered: Option[String]): Unit = {
    val incoming = req.agentVersion.trim
    // OnBoard holds the device row lock. A concurrent collector may only fill a
    // missing legacy version, never replace an observed scheduler build.
    val assignment = registered match {
      case _ if incoming.isEmpty => ""
      case Some(saved) if saved == incoming => ""
      case Some(_) => ", agent_version=?"
      case None => ", agent_version=CASE WHEN agent_version IS NULL OR btrim(agent_version)='' THEN ? ELSE agent_version END"
    }
    // Legacy collectors may omit the license. An explicit different license
    // must not overwrite the profile of an already bound installation.
    val checkProfileLicense = registered.isEmpty && req.licenseGuid.nonEmpty
    val guard = if (checkProfileLicense)
      """ AND NOT EXISTS (SELECT 1 FROM agent_license_binding b
         |  WHERE b.agent_guid="0508_device".agent_guid AND b.license_guid<>?)""".stripMargin
    else ""
    val updateSQL =
      s"""
         |update "0508_device" set last_online_timestamp=?, status='online',
         |name=COALESCE(?,name), category=COALESCE(?,category),
         |adapter_info=COALESCE(?,adapter_info), kernel_version=COALESCE(?,kernel_version),
         |mac_address=COALESCE(?,mac_address)$assignment where agent_guid = ?$guard
         |""".stripMargin
    val statement = connection.prepareStatement(updateSQL)

    // Proto3 cannot distinguish missing from empty. These reports have no
    // explicit clear operation. Bind the original text for a valid observation.
    def observed(value: String): String = if (value.trim.isEmpty) null else value

    try {
      statement.setLong(1, System.currentTimeMillis())
      statement.setString(2, observed(req.name))
      statement.setString(3, observed(req.agentCategory))
      statement.setString(4, observed(req.adapterInfo))
      statement.setString(5, observed(req.agentKernelVersion))
      val mapping = req.ipInterfaceMacPair
      statement.setString(6, if (mapping.trim == "null") null else observed(mapping))
      if (assignment.nonEmpty) statement.setString(7, incoming)
      val guidIndex = if (assignment.isEmpty) 7 else 8
      statement.setString(guidIndex, req.agentGuid)
      if (checkProfileLicense) statement.setString(guidIndex + 1, req.licenseGuid)
      if (statement.executeUpdate() != 1) throw new SQLException("Device report did not update one row")
    } finally statement.close()
  }

  def insertAgentDevice(connection: Connection, req: AgentOnBoardRequest): Unit = {
    val insertSQL =
      s"""
         |insert into "0508_device" (agent_guid,name,category,status,adapter_info, last_online_timestamp, deploy_timestamp, kernel_version,agent_version, mac_address) values(?,?,?,?,?,?,?,?,?,?)
         |""".stripMargin
    val statement = connection.prepareStatement(insertSQL)
    statement.setString(1, req.agentGuid)
    statement.setString(2, req.name)
    statement.setString(3, req.agentCategory)
    statement.setString(4, "online")
    statement.setString(5, req.adapterInfo)
    statement.setLong(6, System.currentTimeMillis())
    statement.setLong(7, System.currentTimeMillis())
    statement.setString(8, req.agentKernelVersion)
    statement.setString(9, req.agentVersion.trim)
    statement.setString(10, req.ipInterfaceMacPair)
    try {
      if (statement.executeUpdate() != 1) throw new SQLException("Device insert did not affect one row")
    } finally statement.close()
  }

  def allocateLicense(connection: Connection, req: AgentOnBoardRequest): Unit = {
    require(!connection.getAutoCommit)
    val binding = connection.prepareStatement(
      "INSERT INTO agent_license_binding (agent_guid, license_guid) VALUES (?, ?)")
    try {
      binding.setString(1, req.agentGuid)
      binding.setString(2, req.licenseGuid)
      if (binding.executeUpdate() != 1) throw new SQLException("Device allocation failed")
    } finally binding.close()

    val charge = connection.prepareStatement(
      """UPDATE "0508_license_management" SET license_consumption=license_consumption+1
         |WHERE license_guid=? AND license_consumption<license_capacity""".stripMargin)
    try {
      charge.setString(1, req.licenseGuid)
      if (charge.executeUpdate() != 1) throw new SQLException("Device charge failed")
    } finally charge.close()
  }
}
