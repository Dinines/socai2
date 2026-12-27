package com.bdw.http.controller

import com.bdw.http.service._
import zio.http._

object bdw_da_ScheduleController {
  def apply(): Routes[Any, Nothing] =
    Routes(
      Method.POST / Root / "ScheduleFolderInfo" -> ReportHandler("ScheduleFolderInfo", ScheduleReportFolderInfoService.processScheduleReportFolderInfoService),
      Method.POST / Root / "ScheduleNetworkList" -> ReportHandler("ScheduleNetworkList", ScheduleReportNetworkListService.processScheduleReportNetworkListService),
      Method.POST / Root / "ScheduleNetworkTraffic" -> ReportHandler("ScheduleNetworkTraffic", ScheduleReportNetworkTrafficService.processScheduleReportNetworkTrafficService),
      Method.POST / Root / "ScheduleProcessList" -> ReportHandler("ScheduleProcessList", ScheduleReportProcessListService.processScheduleReportProcessListService),
      Method.POST / Root / "ScheduleTaskList" -> ReportHandler("ScheduleTaskList", ScheduleReportTaskListService.processScheduleReportTaskListService),
      Method.POST / Root / "ScheduleServiceList" -> ReportHandler("ScheduleServiceList", ScheduleReportServiceListService.processScheduleReportServiceListService)
    ).sandbox
}
