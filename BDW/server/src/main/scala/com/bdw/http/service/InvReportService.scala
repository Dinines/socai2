package com.bdw.http.service

import bdw_report.bdw_report.{ClientInvResultResp, ServerResponse}
import com.bdw.application.ProbeService.process_bdwInvClientInvResReport
import scalapb.json4s
import zio.{Task, ZIO}

object InvReportService {
  def processInvReportService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[ClientInvResultResp](request)
      val resp: ServerResponse = process_bdwInvClientInvResReport(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
