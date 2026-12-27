package com.bdw.http.service

import bdw_report.bdw_report.{ScheduleTaskResponse, ServiceListInfoResp}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportServiceList
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportServiceListService {
  def processScheduleReportServiceListService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[ServiceListInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportServiceList(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
