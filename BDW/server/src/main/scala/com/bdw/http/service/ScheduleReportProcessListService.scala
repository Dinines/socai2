package com.bdw.http.service

import bdw_report.bdw_report.{ProcessListInfoResp, ScheduleTaskResponse}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportProcessList
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportProcessListService {
  def processScheduleReportProcessListService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[ProcessListInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportProcessList(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
