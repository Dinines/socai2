package com.bdw.http.controller

import com.bdw.http.service.{AgentInfoReportService, AgentOnBoardService, AgentStatusService}
import zio.http._

object bdw_mg_AgentController {
  def apply(): Routes[Any, Nothing] =
    Routes(
      Method.GET / Root / "AgentPing" ->
        Handler.succeed(Response.text("BDW_PONG").addHeader("Cache-Control", "no-store")),
      Method.POST / Root / "AgentOnBoard" -> ReportHandler("AgentOnBoard", AgentOnBoardService.processAgentOnBoardService),
      Method.POST / Root / "AgentInfoReport" -> ReportHandler("AgentInfoReport", AgentInfoReportService.processAgentInfoReportService),
      Method.POST / Root / "AgentStatus" -> ReportHandler("AgentStatus", AgentStatusService.processAgentStatusService)
    )
}
