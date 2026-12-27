package com.bdw.application

import bdw_report.bdw_report._
import com.bdw.config.BConfig.bdw_file_extension
import com.bdw.storage.postgres.ScheduledReportRepository
import com.google.gson.Gson
import java.sql.Connection
import java.util.UUID
import scala.collection.mutable.ArrayBuffer
import scala.collection.JavaConverters._

trait ScheduledReports extends AlertPersistence {
  private case class folder_check_alert_detail(file_name: String, newMd5: String, oldMd5: String, kind: String)

  def insertScheduleReportFolderInfo(connection: Connection, req: FolderInfoResp): ScheduleTaskResponse = {
    val reqUUID = {
      if (req.uuid.length > 3) req.uuid
      else UUID.randomUUID().toString
    }
    val res = processFolderCompare(req)
    val alertDetailBuffer = ArrayBuffer.empty[folder_check_alert_detail]
    res.foreach(
      t => {

        if (t._2.oldMd5.isEmpty) {
          alertDetailBuffer.append(folder_check_alert_detail(t._2.fileName, t._2.md5, t._2.oldMd5, "new_file"))
        } else if (t._2.md5.isEmpty) {
          alertDetailBuffer.append(folder_check_alert_detail(t._2.fileName, t._2.md5, t._2.oldMd5, "del_file"))
        } else {
          alertDetailBuffer.append(folder_check_alert_detail(t._2.fileName, t._2.md5, t._2.oldMd5, "mod_file"))
        }
      }
    )
    val alertDetailFolder = if (bdw_file_extension.nonEmpty) {

      alertDetailBuffer.filter(folder => bdw_file_extension.exists(folder.file_name.endsWith))
    } else {
      alertDetailBuffer
    }
    if (alertDetailFolder.nonEmpty) {
      val gson = new Gson()
      val detail = gson.toJson(alertDetailFolder.toArray)

      val iocMap = Map("file_path" -> req.monitorPath).asJava
      val iocSingleAgentMap = Map("file_path" -> req.monitorPath, "agent" -> req.agentGuid).asJava

      val iocJson = gson.toJson(iocMap)
      val incidentKey = gson.toJson(iocSingleAgentMap)
      withIncidentTransaction(connection, req.agentGuid) {
        val now = System.currentTimeMillis()
        withSingleKeyIncident(connection, incidentKey, reqUUID, now, req.timestamp) { incidentId =>
          insertAlertTable(connection = connection,
            uuid = reqUUID,
            agent_guid = req.agentGuid,
            timestamp = req.timestamp,
            detection_timestamp = System.currentTimeMillis(),
            src_port = None,
            dst_port = None,
            src_address = None,
            dst_address = None, folder_path = Some(req.monitorPath), file_name = None, md5 = None, protocol = None,
            ioc = Some(iocJson), detection_source = DetectionSource.ScheduleFolderCheck, category = 4,
            incident_uuid = incidentId, alert_level = "compromised", detail = Some(detail), command = None, process_name = None, inv_id = None)
        }
      }

      insertInvestigationFromAlert(connection, reqUUID, req.agentGuid, "NetLS")
      insertInvestigationFromAlert(connection, reqUUID, req.agentGuid, "ScheduleTaskLS")
      insertInvestigationFromAlert(connection, reqUUID, req.agentGuid, "ProcessLS")
      insertInvestigationFromAlert(connection, reqUUID, req.agentGuid, "ServiceLS")
    }

    new ScheduleTaskResponse().withUuid(reqUUID).withCode(0)
  }

  def insertScheduleReportProcessList(connection: Connection, inv_uuid: String, agent_guid: String, resp: String): ScheduleTaskResponse = {
    ScheduledReportRepository.insertScheduleRawInfo(connection, "ProcessLS", inv_uuid, agent_guid, resp)
    new ScheduleTaskResponse().withUuid(inv_uuid).withCode(0)
  }

  def insertScheduleReportServiceList(connection: Connection, inv_uuid: String, agent_guid: String, resp: String): ScheduleTaskResponse = {
    ScheduledReportRepository.insertScheduleRawInfo(connection, "ServiceLS", inv_uuid, agent_guid, resp)
    new ScheduleTaskResponse().withUuid(inv_uuid).withCode(0)
  }

  def insertScheduleReportScheduleTaskList(connection: Connection, inv_uuid: String, agent_guid: String, resp: String): ScheduleTaskResponse = {
    ScheduledReportRepository.insertScheduleRawInfo(connection, "ScheduleTaskLS", inv_uuid, agent_guid, resp)
    new ScheduleTaskResponse().withUuid(inv_uuid).withCode(0)
  }

  def insertScheduleReportNetworkList(connection: Connection, inv_uuid: String, agent_guid: String, resp: String): ScheduleTaskResponse = {
    ScheduledReportRepository.insertScheduleRawInfo(connection, "NetLS", inv_uuid, agent_guid, resp)
    new ScheduleTaskResponse().withUuid(inv_uuid).withCode(0)
  }

  def insertScheduleReportNetworkTraffic(connection: Connection, req: NetworkTrafficInfoResp): ScheduleTaskResponse = {
    ScheduledReportRepository.insertNetworkTraffic(connection, req)

    new ScheduleTaskResponse().withUuid(req.uuid).withCode(0)
  }

  case class file_tuple(fileName: String, md5: String, oldMd5: String)

  def processFolderCompare(req: FolderInfoResp): Map[String, file_tuple] =
    FolderComparison.compare(req, file_tuple.apply)
}
