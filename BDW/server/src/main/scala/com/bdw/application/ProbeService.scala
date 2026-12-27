package com.bdw.application

import bdw_report.bdw_report._
import com.bdw.application.ProbeOperations._
import com.bdw.pool.postgres.PostgresPool
import com.bdw.storage.postgres.DeviceRepository
import org.apache.logging.log4j.{LogManager, Logger}

import java.sql.Connection

object ProbeService {
  val logger: Logger = LogManager.getLogger(this.getClass)

  // Let the HTTP handlers report a non-success code on a rejected write.
  // A default protobuf response would serialize the success code.
  private def withReportConnection[A](report: Connection => A): A = {
    val connection = PostgresPool.getConnection()
    try report(connection) finally connection.close()
  }

  def process_bdwDaAlertReport(req: AlertReport): AlertResponse =
    withReportConnection { connection =>
      val response = processAlert(connection, req)
      updateClientOnlineStatus(connection, req.agentGuid)
      response
    }

  def process_bdwMonAgentStatus(request: BdwStatus): BdwResp =
    withReportConnection { connection =>
      DeviceRepository.withTransaction(connection) {
        if (!addMonitorStatus(connection, request))
          throw new java.sql.SQLException("Heartbeat insert did not affect one row")
        if (DeviceRepository.updateClientOnlineStatus(connection, request.agentGuid) != 1)
          throw new java.sql.SQLException("Heartbeat did not update one device")
        BdwResp().withCode(0)
      }
    }

  def process_bdwDaAgentRulesDownload(req: AgentRulesQueryRequest): AgentRulesQueryResponse = {
    var connection: Connection = null
    try {
      connection = PostgresPool.getConnection()
      val resp: AgentRulesQueryResponse = queryAgentRulesByCategory(connection, req.deviceCategory, req.queryGuid, req.agentGuid)

      updateClientOnlineStatus(connection, req.agentGuid)

      resp
    } catch {
      case exception: Exception => {
        logger.error("process_bdwDaAgentRulesDownload failed: " + exception.getClass.getSimpleName)

        val resp: AgentRulesQueryResponse = new AgentRulesQueryResponse()
        resp
      }
    } finally {
      if (connection != null) {
        connection.close()
      }
    }
  }

  // The deployed HTTP scheduler sends 0, older schemas document 1 as success.
  // A failed collector may still have partial output. Do not persist it as finished.
  private def withInventory(code: Int, id: String, agent: String)
                           (save: Connection => ScheduleTaskResponse): ScheduleTaskResponse = {
    require((code == 0 || code == 1) && id.trim.nonEmpty && agent.trim.nonEmpty,
      "invalid inventory status or identity")
    withReportConnection(save)
  }

  def process_bdwDaScheduleReportProcessList(req: ProcessListInfoResp): ScheduleTaskResponse =
    withInventory(req.code, req.uuid, req.agentGuid) { connection =>
      require(req.rawInfo.exists(c => !Character.isWhitespace(c) && !Character.isSpaceChar(c) && c != 0x85), "missing process inventory")
      insertScheduleReportProcessList(connection, req.uuid, req.agentGuid, req.rawInfo)
    }

  def process_bdwDaScheduleReportFolderInfo(req: FolderInfoResp): ScheduleTaskResponse = {
    var connection: Connection = null
    try {
      connection = PostgresPool.getConnection()
      val resp: ScheduleTaskResponse = insertScheduleReportFolderInfo(connection, req)
      resp
    } catch {
      case exception: Exception => {
        logger.error("process_bdwDaScheduleReportFolderInfo failed: " + exception.getClass.getSimpleName)

        val resp: ScheduleTaskResponse = new ScheduleTaskResponse()
        resp
      }
    } finally {
      if (connection != null) {
        connection.close()
      }
    }
  }

  def process_bdwDaScheduleReportServiceList(req: ServiceListInfoResp): ScheduleTaskResponse =
    withInventory(req.code, req.uuid, req.agentGuid) { connection =>
      insertScheduleReportServiceList(connection, req.uuid, req.agentGuid, req.rawInfo.getOrElse(throw new IllegalArgumentException("missing inventory payload")))
    }

  def process_bdwDaScheduleReportScheduleTaskList(req: ScheduleTaskListInfoResp): ScheduleTaskResponse =
    withInventory(req.code, req.uuid, req.agentGuid) { connection =>
      insertScheduleReportScheduleTaskList(connection, req.uuid, req.agentGuid, req.rawInfo.getOrElse(throw new IllegalArgumentException("missing inventory payload")))
    }

  def process_bdwDaScheduleReportNetworkList(req: NetworkListInfoResp): ScheduleTaskResponse =
    withInventory(req.code, req.uuid, req.agentGuid) { connection =>
      insertScheduleReportNetworkList(connection, req.uuid, req.agentGuid, req.rawInfo.getOrElse(throw new IllegalArgumentException("missing inventory payload")))
    }

  def process_bdwDaScheduleReportNetworkTraffic(req: NetworkTrafficInfoResp): ScheduleTaskResponse =
    withReportConnection { connection =>
      DeviceRepository.withTransaction(connection) {
        insertScheduleReportNetworkTraffic(connection, req)
      }
    }

  def process_bdwMgInfoReport(req: AgentOnBoardRequest): AgentOnBoardResponse =
    withReportConnection(connection => processInfoReport(connection, req))

  def process_bdwMgAgentOnBoard(req: AgentOnBoardRequest): AgentOnBoardResponse = {
    var connection: Connection = null
    try {
      connection = PostgresPool.getConnection()

      val resp: AgentOnBoardResponse = processAgentOnBoard(connection, req)
      resp
    } catch {
      case exception: Exception => {
        logger.error("process_bdwMgAgentOnBoard failed: " + exception.getClass.getSimpleName)

        val resp: AgentOnBoardResponse = new AgentOnBoardResponse()
        resp
      }
    } finally {
      if (connection != null) {
        connection.close()
      }
    }
  }

  def process_bdwInvClientInvRequest(req: ClientInvFetchCommandReq): ClientInvCommandResp = {
    var connection: Connection = null
    try {
      connection = PostgresPool.getConnection()
      val taskInfo = claimInvTasks(connection, req.uuid, req.agentGuid)

      if (taskInfo.nonEmpty) ClientInvCommandResp.of(req.agentGuid, req.uuid, req.ts, taskInfo)
      else new ClientInvCommandResp().withCategory(Seq.empty[InvCommand])
    } catch {
      case exception: Exception => {
        logger.error("process_bdwInvClientInvRequest failed: " + exception.getClass.getSimpleName)

        val resp: ClientInvCommandResp = new ClientInvCommandResp()
        resp
      }
    } finally {
      if (connection != null) {
        connection.close()
      }
    }
  }

  def process_bdwInvClientInvResReport(req: ClientInvResultResp): ServerResponse = {
    var connection: Connection = null
    try {
      connection = PostgresPool.getConnection()

      // Let ReportHandler reject mismatched, duplicate or failed writes with HTTP 400/code 3.
      finishInvTask(connection, req)
    } finally {
      if (connection != null) {
        connection.close()
      }
    }
  }
}
