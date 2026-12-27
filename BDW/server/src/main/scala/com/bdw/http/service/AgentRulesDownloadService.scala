package com.bdw.http.service

import bdw_report.bdw_report.{AgentRulesQueryRequest, AgentRulesQueryResponse}
import com.bdw.application.ProbeService.process_bdwDaAgentRulesDownload
import scalapb.json4s
import zio.{Task, ZIO}

object AgentRulesDownloadService {
  def processAgentRulesDownloadService(request: AgentRulesQueryRequest): Task[String] = {
    ZIO.attempt {
      val resp: AgentRulesQueryResponse = process_bdwDaAgentRulesDownload(request)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }.catchAll { error =>
      ZIO.fail(new Exception(s"Error in processAgentRulesDownloadService: ${error.getMessage}"))
    }
  }
}
