package com.bdw.http

import com.bdw.application.BashrcCheck
import com.bdw.config.BConfig
import com.bdw.http.controller._
import com.bdw.pool.postgres.PostgresPool
import zio.ZLayer
import zio.http.Server

object HttpServer extends zio.ZIOAppDefault {
  BashrcCheck.verifyRules()
  PostgresPool.verifySchema()

  private val httpConfig = Server.Config.default
    .port(BConfig.httpPort)
    .enableRequestStreaming

  private val appRoutes =
    bdw_da_AgentRulesDownloadController() ++
      bdw_da_AlertReportController() ++
      bdw_da_ScheduleController() ++
      bdw_inv_InvController() ++
      bdw_mg_AgentController() ++
      bdw_mg_AgentDownloadController() ++
      AgentUpdateController()

  def run = Server.serve(appRoutes).provide(
    ZLayer.succeed(httpConfig),
    Server.live
  )
}
