package com.bdw.application

import bdw_report.bdw_report.InvestigationCategory.{CheckBashrc, CheckBracketedProcess, CheckKernelModule, CheckKernelSyms, CheckSupProcess}
import bdw_report.bdw_report._
import com.bdw.storage.postgres.InvestigationRepository
import java.sql.Connection

trait InvestigationTasks extends AlertPersistence with InvestigationChecks {
  case class AlertAbstract(processName: String, processId: Int, cmdLine: String) {
    override def toString: String = {
      s"processName: ${processName}; processId${processId}; cmdLine:${cmdLine}"
    }
  }

  def claimInvTasks(connection: Connection, uuid: String, agentGuid: String): Array[InvCommand] = {
    var tasks = Array.empty[InvCommand]
    withIncidentTransaction(connection, agentGuid) {
      tasks = InvestigationRepository.getClientInvTasks(connection, uuid, agentGuid)
      if (tasks.nonEmpty) InvestigationRepository.updateInvStatus(connection, tasks)
    }
    tasks
  }

  def insertAlertFromCheckSupProcess(connection: Connection, ax: Array[AlertAbstract], inv_id: String, agent_guid: String, cate: Int): String =
    if (ax.length > 0) {
      InvestigationRepository.insertAlert(connection, inv_id, agent_guid, cate, ax.map(_.toString).mkString("\n"))
    } else {
      ""
    }

  def insertAlertFromCheckKernel(connection: Connection, ax: Array[String], inv_id: String, agent_guid: String, cate: Int): String =
    if (ax.length > 0) {
      InvestigationRepository.insertAlert(connection, inv_id, agent_guid, cate, ax.map(_.toString).mkString("\n"))
    } else {
      ""
    }

  def insertAlertFromCheckBashrc(connection: Connection, ax: String, inv_id: String, agent_guid: String, cate: Int): String =
    if (ax.length > 10) {
      InvestigationRepository.insertAlert(connection, inv_id, agent_guid, cate, ax)
    } else {
      ""
    }

  def finishInvTask(connection: Connection, request: ClientInvResultResp): ServerResponse = {
    withIncidentTransaction(connection, request.agentGuid) {
      InvestigationRepository.lockProcessing(connection, request)
      finishLocked(connection, request)
    }
    new ServerResponse().withCode(0).withInvUuid(request.invUuid).withAgentGuid(request.agentGuid)
  }

  private def finishLocked(connection: Connection, request: ClientInvResultResp): Unit = {
    val nowTimestamp = System.currentTimeMillis()
    val (alertRaw, ids) = request.category match {
      case CheckSupProcess =>
        val alertRes = getCheckSupProcessAlertAttry(request.resultRaw)
        val detail = alertRes.map(_.toString).mkString("\n")
        val id = insertAlertFromCheckSupProcess(connection, alertRes, request.invUuid, request.agentGuid, 20)
        (detail, id)
      case CheckBracketedProcess =>
        val alertRes = getBracketedProcessAlertAttry(request.resultRaw)
        val detail = alertRes.map(_.toString).mkString("\n")
        val id = insertAlertFromCheckSupProcess(connection, alertRes, request.invUuid, request.agentGuid, 21)
        (detail, id)
      case CheckKernelModule =>
        val alertRes = getKernelModuleAlertAttry(request.resultRaw)
        val detail = alertRes.mkString("\n")
        val id = insertAlertFromCheckKernel(connection, alertRes, request.invUuid, request.agentGuid, 22)
        (detail, id)
      case CheckKernelSyms =>
        val alertRes = getKernelSysCallAlertAttry(request.resultRaw)
        val detail = alertRes.map(_.toString).mkString("\n")
        val id = insertAlertFromCheckKernel(connection, alertRes, request.invUuid, request.agentGuid, 23)
        (detail, id)
      case CheckBashrc =>
        val alertRes = BashrcCheck.checkEnv(request.resultRaw)
        val detail = alertRes
        val id = insertAlertFromCheckBashrc(connection, alertRes, request.invUuid, request.agentGuid, 24)
        (detail, id)
      case _ => ("", "")
    }

    if (ids.length > 2) {
      insertIncidentID(connection, ids, nowTimestamp, nowTimestamp, nowTimestamp, nowTimestamp)
      InvestigationRepository.finishWithAlert(connection, request, nowTimestamp, alertRaw, ids)
    } else {
      InvestigationRepository.finishWithoutAlert(connection, request, nowTimestamp)
    }
  }
}
