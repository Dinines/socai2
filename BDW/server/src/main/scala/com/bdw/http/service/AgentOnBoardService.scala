package com.bdw.http.service

import bdw_report.bdw_report.{AgentOnBoardRequest, AgentOnBoardResponse}
import com.bdw.application.ProbeService.process_bdwMgAgentOnBoard
import scalapb.json4s
import zio.{Task, ZIO}

object AgentOnBoardService {
  def processAgentOnBoardService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[AgentOnBoardRequest](request)
      val resp: AgentOnBoardResponse = process_bdwMgAgentOnBoard(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
