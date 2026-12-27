package com.bdw.application

import com.bdw.storage.postgres.AlertRepository
import com.bdw.storage.redis.{IncidentStore, InvestigationWindow}
import java.sql.Connection

trait AlertPersistence extends ProbeContext with AlertRepository {
  case class SyslogAlert(uuid: String, ioc: String, agent_guid: String, timestamp: Long, detection_source: String, detail: String)

  protected lazy val incidentStore = new IncidentStore

  def timePeriodForInvestigation(agentGuid: String): Boolean =
    InvestigationWindow.shouldInvestigate(agentGuid, daSedis)

  // The caller holds the per-agent lock in withIncidentTransaction.
  protected final def withSingleKeyIncident(connection: Connection, key: String, uuid: String,
                                            now: Long, reportedAt: Long)(insertAlert: String => Unit): Unit = {
    val mapping = incidentStore.readRemoteKeys(key, None)
    mapping.ipIncident match {
      case Some(incidentId) =>
        requireIncident(connection, incidentId)
        updateIncidentIDTs(connection, incidentId, now, reportedAt)
        insertAlert(incidentId)
      case None =>
        insertIncidentID(connection, uuid, now, now, reportedAt, reportedAt)
        insertAlert(uuid)
        incidentStore.bindRemoteKeys(mapping, uuid)
    }
  }
}
