package com.bdw.application
import com.google.gson.Gson
import com.bdw.config.BConfig
import java.util.regex.Pattern

import scala.io.Source
import scala.util.{Failure, Success, Try}

object BashrcCheck {


  case class Alert(
                    reason: String,
                    dangerousVars: List[(String, String)], // 变量名和对应的行文本
                    suggestion: String
                  )

  case class RuleDef(
                      dangerousKeys:  java.util.List[String],
                      valueCheck: String,
                      reason: String,
                      suggestion: String
                    )

  case class EnvCheckRule(
                           dangerousKeys: List[String],
                           valueCheck: String => Boolean,
                           reason: String,
                           suggestion: String
                         )

  import scala.collection.JavaConverters._
  def loadRulesFromFile(filename: String): Try[List[EnvCheckRule]] = Try {
    val source = Source.fromFile(filename, "UTF-8")
    val json = try source.mkString finally source.close()
    val defs = new Gson().fromJson(json, classOf[Array[RuleDef]])
    require(defs != null && defs.nonEmpty, "Empty rule file")
    defs.toList.map { rule =>
      val keys = rule.dangerousKeys.asScala.toList
      require(keys.nonEmpty && keys.forall(k => k != null && k.trim.nonEmpty), "Missing rule keys")
      require(rule.reason != null && rule.suggestion != null, "Missing rule description")
      val pattern = Pattern.compile(rule.valueCheck)
      EnvCheckRule(keys, value => pattern.matcher(value).matches(), rule.reason, rule.suggestion)
    }
  }

    def parseEnvVars(envStr: String): Map[String, (String, String)] = {
      envStr.split("\n")
        .filter(_.trim.nonEmpty)
        .map(_.trim.replaceFirst("^export\\s+", ""))
        .collect {
          case line if line.contains("=") =>
            val parts = line.split("=", 2)
            val key = parts(0).trim
            val value = parts(1).trim.replaceAll("^['\"]|['\"]$", "")
            (key, (value, line)) // 记录变量值和原始行文本
        }.toMap
    }

    def analyze(envStr: String, rules: List[EnvCheckRule]): List[Alert] = {
      val env = parseEnvVars(envStr)

      rules.flatMap { rule =>
        val triggeredVars = rule.dangerousKeys
          .flatMap { key =>
            env.get(key) match {
              case Some((value, line)) if rule.valueCheck(value) =>
                Some((key, line))
              case _ => None
            }
          }
          .distinct

        if (triggeredVars.nonEmpty) Some(Alert(
          rule.reason,
          triggeredVars.toList,
          rule.suggestion
        )) else None
      }
    }

    def formatAlerts(alerts: List[Alert]): String = {
      alerts.map { alert =>
        s"""【告警】
           |原因：${alert.reason}
           |危险变量及所在行：
           |${alert.dangerousVars.map { case (varName, line) => s"变量名: $varName，所在行: $line" }.mkString("\n")}
           |\n建议：${alert.suggestion}
           |""".stripMargin
      }.mkString("\n")
    }
  private lazy val activeRules = loadRulesFromFile(BConfig.envRulesPath) match {
    case Success(rules) => rules
    case Failure(_) => throw new IllegalStateException("BDW environment rule file unavailable or invalid")
  }

  def verifyRules(): Unit = require(activeRules.nonEmpty, "No environment rules")

  def checkEnv(input: String): String = formatAlerts(analyze(input, activeRules))
}
