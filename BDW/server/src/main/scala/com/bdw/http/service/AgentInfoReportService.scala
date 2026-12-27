package com.bdw.http.service

import bdw_report.bdw_report.{AgentOnBoardRequest, AgentOnBoardResponse}
import com.bdw.application.ProbeService.process_bdwMgInfoReport
import scalapb.json4s
import zio.{Task, ZIO}

object AgentInfoReportService {
  def processAgentInfoReportService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[AgentOnBoardRequest](request)
      val resp: AgentOnBoardResponse = process_bdwMgInfoReport(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
