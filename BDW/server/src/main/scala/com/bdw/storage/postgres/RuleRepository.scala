package com.bdw.storage.postgres

import java.sql.Connection
import scala.collection.mutable
import scala.collection.mutable.ArrayBuffer

private[bdw] object RuleRepository {
  private val FILE_BLACK_LIST = "\"0508_file_black_list\""
  private val WHITE_LIST_IP = "\"0508_ip_white_list\""
  private val BLACK_LIST_IP = "\"0508_ip_black_list\""
  private val COMMAND_RULE = "\"0508_command_rule_list\""

  final case class FileRow(id1: Int, fileName: String, md5: String, filePath: String)
  final case class WhiteListRow(id1: Int, ip: String, port: Int, processName: String)
  final case class BlackListRow(id1: Int, ip: String, port: Int)
  final case class CommandRow(id1: Int, command: String, level: Int)
  final case class AgentConfigRow(
    sysModule: String,
    rcD: String,
    bpfOn: String,
    ifName: String,
    netstatBashOn: String,
    fileWatchList: String,
    fileCheckList: String,
    fileCheckFreq: Int,
    rulesUpdate: Int,
    scheduleInvestigation: Int,
    fileCheckExtension: String,
    maxKb: Int,
    maxPerc: String
  )

  def readFileBlackLists(connection: Connection, category: String = "empty", device_id: String = "empty"): Array[FileRow] = {
    val querySql = s"select id,file_name, md5, file_path from ${FILE_BLACK_LIST} where scope='global' OR (scope IN ('group','category') AND category=?) OR (scope='device' AND device_id=?);"
    val states = connection.prepareStatement(querySql)
    states.setString(1, category)
    states.setString(2, device_id)

    val result = states.executeQuery()
    val buffer = ArrayBuffer.empty[FileRow]
    while (result.next()) {
      val id1 = result.getInt(1)

      val file_name = result.getString(2)

      val md5 = result.getString(3)
      val file_path = result.getString(4)
      buffer.append(FileRow(id1, file_name, md5, file_path))
    }
    buffer.toArray
  }

  def readAgentConfig(connection: Connection, device_id: String): Option[AgentConfigRow] = {
    val querySql = s"""select sys_module, rc_d, bpf_on, if_name, netstat_bash_on, file_watch_list, file_check_list, file_check_freq, rules_update, schedule_investigation, file_check_extension, max_kb, max_perc from "0508_device" where agent_guid= ?;"""
    val states = connection.prepareStatement(querySql)
    states.setString(1, device_id)
    val result = states.executeQuery()

    if (result.next()) {
      val bpfOn = result.getString(3)
      val netstatBashOn = result.getString(5)
      val fileWatchList = result.getString(6)
      val fileCheckList = result.getString(7)
      val fileCheckExtension = result.getString(11)
      val fileCheckFreq = result.getInt(8)
      val rulesUpdate = result.getInt(9)
      val scheduleInvestigation = result.getInt(10)
      val sysModule = result.getString(1)
      val rcD = result.getString(2)
      val ifName = result.getString(4)
      val maxKb = result.getInt(12)
      val maxPerc = result.getString(13)

      Some(AgentConfigRow(
        sysModule, rcD, bpfOn, ifName, netstatBashOn, fileWatchList, fileCheckList,
        fileCheckFreq, rulesUpdate, scheduleInvestigation, fileCheckExtension, maxKb, maxPerc
      ))
    } else {
      None
    }
  }

  def readIPWhiteLists(connection: Connection, category: String, device_id: String = "empty"): Array[WhiteListRow] = {
    val querySql = s"select id, address, port, process_name from ${WHITE_LIST_IP} where  scope='global' OR ( scope='category' AND category= ?) OR (scope='device' AND device_id= ?);"
    val states = connection.prepareStatement(querySql)
    states.setString(1, category)
    states.setString(2, device_id)

    val result = states.executeQuery()
    val buffer = ArrayBuffer.empty[WhiteListRow]
    while (result.next()) {
      val id1 = result.getInt(1)
      val address = result.getString(2)
      val port = result.getInt(3)

      val process_name = result.getString(4)
      buffer.append(WhiteListRow(id1, address, port, process_name))
    }

    buffer.toArray
  }

  def readIPBlackLists(connection: Connection, category: String = "empty", device_id: String = "empty"): Array[BlackListRow] = {
    val querySql = s"select id,address, port from ${BLACK_LIST_IP} where scope='global' OR (scope='category' AND category=?) OR (scope='device' AND device_id=?);"
    val states = connection.prepareStatement(querySql)
    states.setString(1, category)
    states.setString(2, device_id)
    val result = states.executeQuery()
    val buffer = ArrayBuffer.empty[BlackListRow]
    while (result.next()) {
      val id1 = result.getInt(1)

      val address = result.getString(2)
      val port = result.getInt(3)

      buffer.append(BlackListRow(id1, address, port))
    }
    buffer.toArray
  }

  def readFileExtensions(connection: Connection): Seq[String] = {
    val querySql = s"select extension from file_extension_exclude where 1 =1 ;"
    val states = connection.prepareStatement(querySql)

    val result = states.executeQuery()
    val buffer = ArrayBuffer.empty[String]
    while (result.next()) {
      val ext = result.getString(1)

      buffer.append(ext)
    }
    buffer.toSeq
  }

  def readCommandDetails(connection: Connection): mutable.Map[String, String] = {
    val querySql = s"select id, command, level ,description from ${COMMAND_RULE} where 1 =1 ;"
    val states = connection.prepareStatement(querySql)

    val result = states.executeQuery()

    val buffer = mutable.Map.empty[String, String]
    while (result.next()) {
      val id1 = result.getInt(1)

      val command = result.getString(2).replace("\\u003d", "=")
      val level = result.getInt(3)
      val description = result.getString(4)
      buffer(id1.toString) = description
    }
    buffer
  }

  def readCommandDescription(connection: Connection, id1: String): String = {
    var description = ""
    val querySql = s"select description from ${COMMAND_RULE} where id = ?;"
    val states = connection.prepareStatement(querySql)
    states.setLong(1, id1.toLong)

    val result = states.executeQuery()

    while (result.next()) {
      description = result.getString(1)
    }
    description
  }

  def readCommandRules(connection: Connection): Array[CommandRow] = {
    // Rules are imported one at a time. Keep their ID order across reloads;
    // severity is not a priority and the client uses the first match.
    val querySql = s"select id, command, level from ${COMMAND_RULE} order by id asc"
    val states = connection.prepareStatement(querySql)

    val result = states.executeQuery()
    val buffer = ArrayBuffer.empty[CommandRow]
    while (result.next()) {
      val id1 = result.getInt(1)

      val command = result.getString(2).replace("\\u003d", "=")
      val level = result.getInt(3)

      buffer.append(CommandRow(id1, command, level))
    }
    buffer.toArray
  }

  def insertCommandIocRules(connection: Connection, level: Int, ioc: String, desc: String): Unit = {
    val insertSQL =
      s"""
         |insert into "0508_command_rule_list" (command,level,description) values(?,?,?)
         |""".stripMargin

    val statement = connection.prepareStatement(insertSQL)
    statement.setString(1, ioc)
    statement.setInt(2, level)
    statement.setString(3, desc)

    statement.addBatch()
    statement.executeBatch()
    statement.close()
  }
}
