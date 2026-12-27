package com.bdw.http.service

import bdw_report.bdw_report.{NetworkTrafficInfoResp, ScheduleTaskResponse}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportNetworkTraffic
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportNetworkTrafficService {
  def processScheduleReportNetworkTrafficService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[NetworkTrafficInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportNetworkTraffic(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
