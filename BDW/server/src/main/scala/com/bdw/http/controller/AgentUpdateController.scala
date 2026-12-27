package com.bdw.http.controller

import com.bdw.http.controller.AgentUpdateProtocol._
import com.bdw.storage.postgres.AgentUpdateRepository
import zio.ZIO
import zio.http._

object AgentUpdateController {
  def apply(): Routes[Any, Nothing] = settings() match {
    case None => Routes.empty
    case Some(config) =>
      Routes(Method.POST / Root / "AgentUpdate" / "claim" -> handler { (request: Request) =>
        val signatures = request.headers.iterator.filter(_.headerName.equalsIgnoreCase(MacHeader))
          .map(_.renderedValue).toList
        val signature = signatures match {
          case value :: Nil => Some(value)
          case _ => None
        }
        request.body.asStream.take(MaxRequestBytes + 1L).runCollect.flatMap { bytes =>
          if (bytes.length > MaxRequestBytes) ZIO.succeed(Response.status(Status.BadRequest))
          else ZIO.attempt(verify(config, bytes.toArray, signature)).flatMap {
            case None => ZIO.succeed(Response.status(Status.Forbidden))
            case Some(claim) =>
              ZIO.attemptBlocking {
                val (status, body, mac) = claim.reply(AgentUpdateRepository.claim(claim.raw, config.skewSeconds))
                val response = if (status == 204) Response.status(Status.NoContent)
                               else Response.json(body).status(Status.fromInt(status))
                response.addHeader(MacHeader, mac)
              }.catchAll { error =>
                ReportHandler.logFailure("AgentUpdate/claim", error)
                ZIO.succeed(Response.status(Status.InternalServerError))
              }
          }
        }.catchAll(_ => ZIO.succeed(Response.status(Status.BadRequest)))
      }) ++ AgentPackageController(config) ++ AgentReportController(config)
  }
}
