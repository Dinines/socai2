package com.bdw.http.controller

import org.apache.logging.log4j.LogManager
import zio.Task
import zio.http._

private[controller] object ReportHandler {
  private val logger = LogManager.getLogger(this.getClass)

  def logFailure(route: String, error: Throwable): Unit =
    logger.error(s"$route failed: ${error.getClass.getName}")

  def apply(route: String, process: String => Task[String]): Handler[Any, Nothing, Request, Response] =
    handler { (request: Request) =>
      request.body.asString.flatMap(process).map(Response.text(_))
    }.catchAll { error =>
      logFailure(route, error)
      Handler.succeed(Response.text("{\"uuid\":\"empty\",\"code\":3}").status(Status.BadRequest))
    }
}
