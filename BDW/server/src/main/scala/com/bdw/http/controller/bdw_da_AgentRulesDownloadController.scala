package com.bdw.http.controller

import bdw_report.bdw_report.AgentRulesQueryRequest
import com.bdw.http.service.AgentRulesDownloadService.processAgentRulesDownloadService
import org.apache.logging.log4j.{LogManager, Logger}
import zio.ZIO
import zio.http._

object bdw_da_AgentRulesDownloadController {
  val logger: Logger = LogManager.getLogger(this.getClass)

  def apply(): Routes[Any, Response] =
    Routes(
      Method.GET / "AgentRulesDownload" -> handler { (req: Request) =>
        val header = req.headers
        val request_pb = new AgentRulesQueryRequest()
          .withQueryGuid(header.get("query_guid").getOrElse("default_queryGuid"))
          .withAgentGuid(header.get("agent_guid").getOrElse("default_agentGuid"))
          .withAgentVersion("")
          .withDeviceCategory(header.get("device_category").getOrElse("default-deviceCategory"))
        processAgentRulesDownloadService(request_pb).flatMap { resp =>
          ZIO.succeed(Response.text(resp))
        }.catchAll { error =>
          logger.error(s"AgentRulesDownload failed: ${error.getClass.getName}")
          ZIO.succeed(Response.text(s"Error: ${error.getMessage}").status(Status.BadRequest))
        }
      }
    )
}
