package com.bdw.http.controller

import com.bdw.http.service.AlertReportService
import org.apache.logging.log4j.{LogManager, Logger}
import zio._
import zio.http._

object bdw_da_AlertReportController {
  val logger: Logger = LogManager.getLogger(this.getClass)

  def apply(): Routes[Any, Nothing] =
    Routes(
      Method.POST / Root / "AlertReport" -> handler { (req: Request) =>
        for {
          jsonString <- req.body.asString.catchAll(err => ZIO.fail(new Exception(s"Failed to read request body: ${err.getMessage}")))
          processingResult <- AlertReportService.processAlertReportService(jsonString).catchAll { err =>
            ZIO.fail(new Exception(s"Failed to process alert report: ${err.getMessage}"))
          }
        } yield Response.text(processingResult)
      }.catchAll {
        case e: Exception if e.getMessage.contains("Failed to read request body") =>
          logger.error("AlertReport body read failed")
          Handler.succeed(Response.text("{\"api\":2,\"code\":1}").status(Status.BadRequest))
        case e: Exception if e.getMessage.contains("Failed to parse JSON") =>
          logger.error("AlertReport JSON parsing failed")
          Handler.succeed(Response.text("{\"api\":2,\"code\":2}").status(Status.BadRequest))
        case e: Exception =>
          logger.error(s"AlertReport failed: ${e.getClass.getName}")
          Handler.succeed(Response.text("{\"api\":2,\"code\":3}").status(Status.BadRequest))
      }
    )
}
