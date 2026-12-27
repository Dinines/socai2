package com.bdw.application

import com.bdw.pool.redis.Sedis
import org.apache.logging.log4j.{LogManager, Logger}

trait ProbeContext {
  val daSedis: Sedis
  val logger: Logger
}

object ProbeOperations extends DeviceRegistration
  with Heartbeats
  with AlertProcessing
  with ScheduledReports
  with InvestigationTasks {
  val daSedis = new Sedis()
  val logger: Logger = LogManager.getLogger(this.getClass)
}
