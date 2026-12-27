package com.bdw.application

import bdw_report.bdw_report._
import com.bdw.storage.postgres.RuleRepository
import org.apache.commons.codec.binary.Base64
import java.sql.Connection
import scala.collection.mutable
import scala.util.Using
import scala.util.control.NonFatal
import scala.io.Source

trait AgentRules extends ProbeContext {
  import RuleRepository.{BlackListRow, CommandRow, FileRow, WhiteListRow}

  private case class AgentConfigStatus(
    sysModule: String,
    rcD: String,
    bpfOn: Boolean,
    ifName: String,
    netstatBashOn: Boolean,
    fileWatchList: List[String],
    fileCheckList: List[String],
    fileCheckFreq: Int,
    rulesUpdate: Int,
    scheduleInvestigation: Int,
    fileCheckExtension: List[String],
    maxKb: Int,
    maxPerc: String
  )

  private def queryAgentConfigStatus(connection: Connection, device_id: String): AgentConfigStatus = {
    val row = RuleRepository.readAgentConfig(connection, device_id).getOrElse {
      logger.warn("Agent configuration not found")
      throw new RuntimeException(s"No agent status found for device_id: $device_id")
    }

    AgentConfigStatus(
      Option(row.sysModule).getOrElse(""),
      Option(row.rcD).getOrElse(""),
      "on".equalsIgnoreCase(row.bpfOn),
      Option(row.ifName).getOrElse(""),
      "on".equalsIgnoreCase(row.netstatBashOn),
      Option(row.fileWatchList).map(_.trim.split(",").toList).getOrElse(List.empty),
      Option(row.fileCheckList).map(_.trim.split(",").toList).getOrElse(List.empty),
      row.fileCheckFreq * 3600,
      row.rulesUpdate * 60,
      row.scheduleInvestigation * 60,
      Option(row.fileCheckExtension).map(_.trim.split(",").toList).getOrElse(List.empty),
      row.maxKb,
      Option(row.maxPerc).getOrElse("")
    )
  }

  private def getFileExtensionFromMySQL(connection: Connection): Seq[String] =
    RuleRepository.readFileExtensions(connection)

  private def getCommandDetailFromMySQL(connection: Connection): mutable.Map[String, String] =
    RuleRepository.readCommandDetails(connection)

  protected def getCommandIDDetailFromMySQL(connection: Connection, id1: String): String = {
    try {
      RuleRepository.readCommandDescription(connection, id1)
    } catch {
      case NonFatal(e) => {
        logger.error("getCommandIDDetailFromMySQL failed: " + e.getClass.getSimpleName)
        ""
      }
    }
  }

  private def fromQueryArrayToAgentRulesQueryResponse(ipWhite: Array[WhiteListRow], ipBlack: Array[BlackListRow], commands: Array[CommandRow], filePath: Array[FileRow], agent_config:AgentConfigStatus,req_id: String) = {
    var net_ioc = NetIOC()

    ipWhite.foreach {
      ip_tuple => {

        var temp_port = ""
        if (ip_tuple.port == 0) {
          temp_port = "*"
        } else {
          temp_port = ip_tuple.port.toString
        }
        val temp_name = Option(ip_tuple.processName).filter(_.nonEmpty).getOrElse("*")
        val temp_hs_rule = s"${ip_tuple.id1},${ip_tuple.ip}:${temp_port}_${temp_name}"
        net_ioc = net_ioc.update(_.whiteListHsRule :+= temp_hs_rule)
      }
    }
    ipBlack.foreach {
      ip_tuple => {

        var temp_port = ""
        var temp_name = ""
        if (ip_tuple.port == 0) {
          temp_port = "*"
        } else {
          temp_port = ip_tuple.port.toString
        }
        temp_name = "*"

        val temp_hs_rule = s"${ip_tuple.id1},${ip_tuple.ip}:${temp_port}_${temp_name}"
        net_ioc = net_ioc.update(_.blackListHsRule :+= temp_hs_rule)
      }
    }

    var agentRulesQueryResponse = new AgentRulesQueryResponse().withNetIoc(net_ioc).withQueryGuid(req_id).withRuleVersion("")
      .withSysModule(agent_config.sysModule)
      .withRcD(agent_config.rcD)
      .withBpfOn(if (agent_config.bpfOn) {
        "on"
      } else {
        "off"
      })
      .withIfName(agent_config.ifName)
      .withNetstatBashOn(if (agent_config.netstatBashOn) {
        "on"
      } else {
        "off"
      })
      .withFileWatchList(agent_config.fileWatchList)
      .withFileCheckList(agent_config.fileCheckList)
      .withFileCheckFreq(agent_config.fileCheckFreq)
      .withRuleUpdate(agent_config.rulesUpdate)
      .withScheduleInvestigation(agent_config.scheduleInvestigation)
      .withFileCheckExtension(agent_config.fileCheckExtension)
      .withMaxKb(agent_config.maxKb)
      .withMaxPerc(agent_config.maxPerc)
    commands.foreach(
      command_level => {
        agentRulesQueryResponse = agentRulesQueryResponse.addCommandIoc(s"${command_level.id1},${command_level.level.toString}#${command_level.command}")
      }
    )
    filePath.foreach(
      file_item => {
        val fileIoc = new FileIOC()
          .withFileName(file_item.fileName)
          .withMd5(Option(file_item.md5).getOrElse(""))
          .withFullPath(Option(file_item.filePath).getOrElse(""))
          .withId(file_item.id1)
        agentRulesQueryResponse = agentRulesQueryResponse.addFileIoc(fileIoc)
      }
    )
    agentRulesQueryResponse
  }

  def queryAgentRulesByCategory(connection: Connection, agent_category: String, query_id: String, agent_guid: String): AgentRulesQueryResponse = {
    val ipBlack = RuleRepository.readIPBlackLists(connection, agent_category, agent_guid)
    val files = RuleRepository.readFileBlackLists(connection, agent_category, agent_guid)
    val commands = RuleRepository.readCommandRules(connection)
    val ipWhite = RuleRepository.readIPWhiteLists(connection, agent_category, agent_guid)
    val config = queryAgentConfigStatus(connection, agent_guid)
    fromQueryArrayToAgentRulesQueryResponse(ipWhite, ipBlack, commands, files, config, query_id)
  }

  def insertCommandIocRules(connection: Connection, level: Int, ioc: String, desc: String) = {

    try {
      RuleRepository.insertCommandIocRules(connection, level, ioc, desc)
    } catch {
      case NonFatal(e) => logger.error("insertCommandIocRules failed: " + e.getClass.getSimpleName)
    }
  }

  def add_command_rules(connection: Connection, fileName: String): Unit = {

    Using(Source.fromFile(fileName)) {
      source =>
        for (line <- source.getLines()) {
          val parts = line.split(",", 3)
          if (parts.length == 3) {
            val level = parts(0).toInt
            val rule = parts(1)
            val description = parts(2)

            if (level == 1 || level == 0) {
              val base64_rule = new String(Base64.encodeBase64(rule.getBytes("utf-8")))

              insertCommandIocRules(connection, level, base64_rule, description)
            } else {
              logger.error("Unsupported command rule level")
            }
          }
        }
    }
  }
}
