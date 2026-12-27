package com.bdw.application

import bdw_report.bdw_report._
import com.google.gson.Gson
import org.apache.commons.codec.binary.Base64
import org.apache.commons.codec.digest.DigestUtils
import java.sql.Connection
import com.bdw.storage.redis.InvestigationWindow
import scala.collection.JavaConverters._

trait AlertProcessing extends AlertPersistence with AgentRules {
  private def processAlertFromRealTimeNetwork(connection: Connection, req: AlertReport): AlertResponse =
    processIncidentAlert(connection, req) {
      val gson = new Gson()
      val iocMap = Map("ip" -> req.dstAddr.getOrElse("empty")).asJava
      val iocSingleAgentMap = Map("ip" -> req.dstAddr.getOrElse("empty"), "agent" -> req.agentGuid).asJava

      val iocJson = gson.toJson(iocMap)
      val incidentKey = gson.toJson(iocSingleAgentMap)
      val now = System.currentTimeMillis()
      withSingleKeyIncident(connection, incidentKey, req.uuid, now, req.timestamp) { incidentId =>
        insertAlertTable(connection = connection,
          uuid = req.uuid,
          agent_guid = req.agentGuid,
          timestamp = req.timestamp,
          detection_timestamp = now,
          src_port = req.srcPort,
          dst_port = req.dstPort,
          src_address = req.srcAddr,
          dst_address = req.dstAddr,
          folder_path = None,
          file_name = None,
          md5 = None,
          protocol = req.protocol,
          ioc = Some(iocJson),
          detection_source = req.detectionSource,
          category = req.alertTemplateCategory.value,
          incident_uuid = incidentId,
          alert_level = req.alertLevel,
          detail = None,
          command = req.processName,
          process_name = req.processName,
          inv_id = None)
      }
    }

  def processAlertFromScheduleFileCheck(connection: Connection, req: AlertReport): AlertResponse =
    processIncidentAlert(connection, req) {
      val gson = new Gson()
      val iocSingleAgentMap = Map("file_name" -> req.fileName.getOrElse("empty"), "agent" -> req.agentGuid).asJava
      val incidentKey = gson.toJson(iocSingleAgentMap)
      val iocJson = req.iocRulesMatch match {
        case 1 => gson.toJson(Map("file_name" -> req.fileName.getOrElse("empty")).asJava)
        case 2 => gson.toJson(Map(
          "file_name" -> req.fileName.getOrElse("empty"),
          "file_path" -> req.folderPath.getOrElse("empty")
        ).asJava)
        case 3 => gson.toJson(Map(
          "file_name" -> req.fileName.getOrElse("empty"),
          "md5" -> req.md5.getOrElse("empty")
        ).asJava)
        case 4 => gson.toJson(Map(
          "file_name" -> req.fileName.getOrElse("empty"),
          "md5" -> req.md5.getOrElse("empty"),
          "file_path" -> req.folderPath.getOrElse("empty")
        ).asJava)
      }
      val now = System.currentTimeMillis()
      withSingleKeyIncident(connection, incidentKey, req.uuid, now, req.timestamp) { incidentId =>
        insertAlertTable(connection = connection,
          uuid = req.uuid,
          agent_guid = req.agentGuid,
          timestamp = req.timestamp,
          detection_timestamp = now,
          src_port = None,
          dst_port = None,
          src_address = None,
          dst_address = None,
          folder_path = req.folderPath,
          file_name = req.fileName,
          md5 = req.md5,
          protocol = None,
          ioc = Some(iocJson),
          detection_source = req.detectionSource,
          category = req.alertTemplateCategory.value,
          incident_uuid = incidentId,
          alert_level = req.alertLevel,
          detail = None,
          command = None,
          process_name = None,
          inv_id = None)
      }
    }

  def processAlertFromRealTimeCommand(connection: Connection, req: AlertReport): AlertResponse =
    processIncidentAlert(connection, req) {
      val gson = new Gson()
      if (req.alertTemplateCategory == AlertTemplate.RemoteResourceGet) {
        processRemoteResourceGet(connection, req, gson)
      } else {
        processCommandRule(connection, req, gson)
      }
    }

  private def encodeCommand(req: AlertReport): String =
    new String(Base64.encodeBase64(req.processName.getOrElse("empty").getBytes("utf-8")))

  private def processRemoteResourceGet(connection: Connection, req: AlertReport, gson: Gson): Unit = {
    val ipByAgent = Map("ip" -> req.dstAddr.getOrElse("empty"), "agent" -> req.agentGuid).asJava
    val ipKey = gson.toJson(ipByAgent)
    val fileKey = req.fileName.map(path => path.substring(path.lastIndexOf('/') + 1)).filter(_.nonEmpty).map { name =>
      val fileByAgent = Map("file_name" -> name, "agent" -> req.agentGuid).asJava
      gson.toJson(fileByAgent)
    }

    val keys = incidentStore.readRemoteKeys(ipKey, fileKey)
    val primaryIncident = keys.ipIncident.orElse(keys.fileIncident).getOrElse(req.uuid)
    val now = System.currentTimeMillis()
    if (keys.ipIncident.isEmpty && keys.fileIncident.isEmpty) {
      insertIncidentID(connection, primaryIncident, now, now, req.timestamp, req.timestamp)
    } else {
      requireIncident(connection, primaryIncident)
      keys.fileIncident.filter(_ != primaryIncident).foreach { oldIncident =>
        updateMySQLIncidentID(connection, oldIncident, newIncidentID = primaryIncident)
        deleteIncidentID(connection, oldIncident)
      }
      // A new file on an existing IP or a merge advances the IP incident's timestamps.
      if (keys.ipIncident.isDefined && fileKey.isDefined && !keys.fileIncident.contains(primaryIncident)) {
        updateIncidentIDTs(connection, primaryIncident, now, req.timestamp)
      }
    }
    val commandBase64 = encodeCommand(req)
    val iocMap = Map("command" -> commandBase64).asJava
    val iocJson = gson.toJson(iocMap).replace("\\u003d", "=")
    insertAlertTable(connection = connection,
      uuid = req.uuid,
      agent_guid = req.agentGuid,
      timestamp = req.timestamp,
      detection_timestamp = now,
      src_port = None,
      dst_port = None,
      src_address = None,
      dst_address = None,
      folder_path = None,
      file_name = req.fileName,
      md5 = None,
      protocol = None,
      ioc = Some(iocJson),
      detection_source = req.detectionSource,
      category = req.alertTemplateCategory.value,
      incident_uuid = primaryIncident,
      alert_level = req.alertLevel,
      detail = None,
      command = Some(commandBase64),
      process_name = None,
      inv_id = None)

    incidentStore.bindRemoteKeys(keys, primaryIncident)
  }

  private def processCommandRule(connection: Connection, req: AlertReport, gson: Gson): Unit = {
    val detail = getCommandIDDetailFromMySQL(connection, req.ruleId.toString)
    val commandBase64 = encodeCommand(req)
    val iocMap = Map("command" -> commandBase64).asJava
    val iocSingleAgentMap = Map("command" -> commandBase64, "agent" -> req.agentGuid).asJava

    val iocJson = gson.toJson(iocMap).replace("\\u003d", "=")
    val incidentKey = gson.toJson(iocSingleAgentMap).replace("\\u003d", "=")
    val now = System.currentTimeMillis()
    withSingleKeyIncident(connection, incidentKey, req.uuid, now, req.timestamp) { incidentId =>
      insertAlertTable(connection = connection,
        uuid = req.uuid,
        agent_guid = req.agentGuid,
        timestamp = req.timestamp,
        detection_timestamp = System.currentTimeMillis(),
        src_port = None,
        dst_port = None,
        src_address = None,
        dst_address = None,
        folder_path = None,
        file_name = None,
        md5 = None,
        protocol = None,
        ioc = Some(iocJson),
        detection_source = req.detectionSource,
        category = req.alertTemplateCategory.value,
        incident_uuid = incidentId,
        alert_level = req.alertLevel,
        detail = Some(detail),
        command = Some(commandBase64),
        process_name = None,
        inv_id = None)
    }
  }

  private def isFileTypeSupported(fileName: String, supportedExtensions: Set[String]): Boolean = {
    val fileExtension = fileName.substring(fileName.lastIndexOf('.') + 1)
    supportedExtensions.contains(fileExtension)
  }

  private def processAlertFromRealTimeFileWatching(connection: Connection, req: AlertReport): AlertResponse =
    processIncidentAlert(connection, req) {
      val gson = new Gson()
      val iocMap = Map("file_name" -> req.fileName.getOrElse("empty"), "file_path" -> req.folderPath.getOrElse("empty")).asJava
      val iocSingleAgentMap = Map("file_name" -> req.fileName.getOrElse("empty"), "agent" -> req.agentGuid).asJava

      val iocJson = gson.toJson(iocMap)
      val incidentKey = gson.toJson(iocSingleAgentMap)
      val now = System.currentTimeMillis()
      withSingleKeyIncident(connection, incidentKey, req.uuid, now, req.timestamp) { incidentId =>
        insertAlertTable(connection = connection,
          uuid = req.uuid,
          agent_guid = req.agentGuid,
          timestamp = req.timestamp,
          detection_timestamp = System.currentTimeMillis(),
          src_port = None,
          dst_port = None,
          src_address = None,
          dst_address = None,
          folder_path = req.folderPath,
          file_name = req.fileName,
          md5 = None,
          protocol = None,
          ioc = Some(iocJson),
          detection_source = req.detectionSource,
          category = req.alertTemplateCategory.value,
          incident_uuid = incidentId,
          alert_level = "watching",
          detail = None,
          command = req.fileEvent,
          process_name = None,
          inv_id = None)
      }
    }

  private def processIncidentAlert(connection: Connection, req: AlertReport)(persist: => Unit): AlertResponse = {
    withIncidentTransaction(connection, req.agentGuid)(persist)
    finishAlert(connection, req)
  }

  private def finishAlert(connection: Connection, req: AlertReport): AlertResponse = {
    // The alert is already committed. Serialize this second phase per agent.
    withIncidentTransaction(connection, req.agentGuid) {
      InvestigationWindow.onAlert(req.agentGuid) {
        insertInvestigationFromAlert(connection, req.uuid, req.agentGuid, "ServiceLS")
        insertInvestigationFromAlert(connection, req.uuid, req.agentGuid, "ScheduleTaskLS")
        insertInvestigationFromAlert(connection, req.uuid, req.agentGuid, "ProcessLS")
        insertInvestigationFromAlert(connection, req.uuid, req.agentGuid, "NetLS")
      }
    }
    new AlertResponse().withCode(0).withApi(0)
  }

  def processAlert(connection: Connection, req: AlertReport): AlertResponse = {
    val report = req.update(_.uuid := DigestUtils.md5Hex(req.uuid.getBytes("utf-8")))
    report.detectionSource match {
      case DetectionSource.RealTimeNetwork => processAlertFromRealTimeNetwork(connection, report)
      case DetectionSource.RealTimeCommand => processAlertFromRealTimeCommand(connection, report)
      case DetectionSource.RealTimeFileWatching => processAlertFromRealTimeFileWatching(connection, report)
      case DetectionSource.ScheduleFileCheck => processAlertFromScheduleFileCheck(connection, report)
      // Folder comparisons and investigation findings have their own endpoints.
      case _ => throw new IllegalArgumentException("Unsupported direct alert source")
    }
  }
}
