package com.bdw.http.service

import bdw_report.bdw_report.{NetworkListInfoResp, ScheduleTaskResponse}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportNetworkList
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportNetworkListService {
  def processScheduleReportNetworkListService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[NetworkListInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportNetworkList(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
