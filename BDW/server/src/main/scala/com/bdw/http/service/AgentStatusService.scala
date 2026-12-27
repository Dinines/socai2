package com.bdw.http.service

import bdw_report.bdw_report.{BdwResp, BdwStatus}
import com.bdw.application.ProbeService.process_bdwMonAgentStatus
import scalapb.json4s
import zio.{Task, ZIO}

object AgentStatusService {
  def processAgentStatusService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[BdwStatus](request)
      val resp: BdwResp = process_bdwMonAgentStatus(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
