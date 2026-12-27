package com.bdw.application

import bdw_report.bdw_report._
import com.bdw.storage.postgres.DeviceRepository
import com.bdw.storage.redis.RegistrationLock
import java.sql.Connection
import scala.util.control.NonFatal

trait DeviceRegistration extends ProbeContext {
  def updateClientOnlineStatus(connection: Connection, agent_guid: String): Unit = {
    DeviceRepository.updateClientOnlineStatus(connection, agent_guid)
    ()
  }

  def processInfoReport(connection: Connection, req: AgentOnBoardRequest): AgentOnBoardResponse = {
    // Only onboarding creates devices. A report racing registration must not
    // claim Online when its UPDATE found no matching row.
    DeviceRepository.updateAgentDeviceInfo(connection, req, None)
    new AgentOnBoardResponse().withCode(0).withStatus(ClientStatus.Online).withAgentGuid(req.agentGuid)
  }

  def processAgentOnBoard(connection: Connection, req: AgentOnBoardRequest): AgentOnBoardResponse = {
    def response(code: Int, status: ClientStatus): AgentOnBoardResponse =
      new AgentOnBoardResponse().withCode(code).withStatus(status).withAgentGuid(req.agentGuid)

    def reject(reason: String, status: ClientStatus = ClientStatus.UnValidLicense): AgentOnBoardResponse = {
      logger.warn("Agent registration rejected: " + reason)
      response(0, status)
    }

    if (req.agentGuid.trim.isEmpty || req.licenseGuid.trim.isEmpty)
      return reject("missing_identity")

    try {
      RegistrationLock.withLock(daSedis) {
        DeviceRepository.withRegistrationTransaction(connection) {
          // Serialize allocation on the license row, then lock the installation
          // and its existing allocation. Only a new installation may bind.
          DeviceRepository.readLicense(connection, req.licenseGuid) match {
            case None => reject("unknown_or_invalid_license")
            case Some(license) =>
              val current = DeviceRepository.registeredVersion(connection, req.agentGuid)
              val allocated = current.isDefined && DeviceRepository.hasAllocation(connection, req)
              if (System.currentTimeMillis() > license.expiry) reject("expired_license")
              else if (current.isDefined) {
                if (!allocated || license.consumption == 0) reject("no_matching_allocation")
                else {
                  DeviceRepository.updateAgentDeviceInfo(connection, req, current)
                  response(0, ClientStatus.Online)
                }
              } else if (license.consumption >= license.capacity) {
                reject("capacity_exhausted", ClientStatus.ErrorOnBoard)
              } else {
                DeviceRepository.insertAgentDevice(connection, req)
                DeviceRepository.allocateLicense(connection, req)
                response(0, ClientStatus.NewlyOnBoard)
              }
          }
        }
      }
    } catch {
      case NonFatal(e) =>
        logger.error("processAgentOnBoard failed: " + e.getClass.getSimpleName)
        response(-1, ClientStatus.UnValidLicense)
    }
  }
}
