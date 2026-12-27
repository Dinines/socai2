package com.bdw.http.service

import bdw_report.bdw_report.{ScheduleTaskListInfoResp, ScheduleTaskResponse}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportScheduleTaskList
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportTaskListService {
  def processScheduleReportTaskListService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[ScheduleTaskListInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportScheduleTaskList(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
