package com.bdw.http.service

import bdw_report.bdw_report.{AlertReport, AlertResponse}
import com.bdw.application.ProbeService.process_bdwDaAlertReport
import scalapb.json4s
import zio.{Task, ZIO}

object AlertReportService {
  def processAlertReportService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[AlertReport](request)
      val resp: AlertResponse = process_bdwDaAlertReport(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }.catchAll { _ =>
      val resp = new AlertResponse().withApi(2).withCode(100)
      val resp_string = new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
      ZIO.fail(new Exception(s"Error in processAlertReportService: ${resp_string}"))
    }
  }
}
