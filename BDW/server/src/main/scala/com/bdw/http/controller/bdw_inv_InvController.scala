package com.bdw.http.controller

import com.bdw.http.service.{InvEnumerateService, InvReportService}
import zio.http._

object bdw_inv_InvController {
  def apply(): Routes[Any, Nothing] =
    Routes(
      Method.GET / Root / "InvEnumerate" -> handler { (req: Request) =>
        InvEnumerateService.processInvEnumerateService(req.headers).map(Response.text(_))
      }.catchAll { error =>
        ReportHandler.logFailure("InvEnumerate", error)
        Handler.succeed(Response.text("{}").status(Status.BadRequest))
      },
      Method.POST / Root / "InvResReport" -> ReportHandler("InvResReport", InvReportService.processInvReportService)
    )
}
