package com.bdw.http.service

import bdw_report.bdw_report.{FolderInfoResp, ScheduleTaskResponse}
import com.bdw.application.ProbeService.process_bdwDaScheduleReportFolderInfo
import scalapb.json4s
import zio.{Task, ZIO}

object ScheduleReportFolderInfoService {
  def processScheduleReportFolderInfoService(request: String): Task[String] = {
    ZIO.attempt {
      val req_proto = json4s.JsonFormat.fromJsonString[FolderInfoResp](request)
      val resp: ScheduleTaskResponse = process_bdwDaScheduleReportFolderInfo(req_proto)
      new json4s.Printer().includingDefaultValueFields.preservingProtoFieldNames.print(resp)
    }
  }
}
