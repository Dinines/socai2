package com.bdw.http.controller

import zio.http._
import java.io.File

object bdw_mg_AgentDownloadController {
  def apply(): Routes[Any, Nothing] =
    Routes(
      Method.GET / "AgentDownload" -> {
        Handler.fromFunctionZIO { (request: Request) =>
          val filePathHeader = request.headers.get("remoteUrl").getOrElse("")
          val file = new File(filePathHeader)
          if (file.exists() && file.isFile) {
            Handler.fromFile(file).apply(request)
          } else {
            Handler.fail(Response.text("not found").status(Status.BadRequest)).apply(request)
          }
        }
      }
    ).sandbox
}
