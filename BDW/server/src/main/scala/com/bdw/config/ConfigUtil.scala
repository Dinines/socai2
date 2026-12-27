package com.bdw.config

import io.github.cdimascio.dotenv.{Dotenv, DotenvException}

object ConfigUtil {

  // 尝试加载 .env 文件，若失败（文件不存在），则设为 None
  private val dotenv: Option[Dotenv] = try {
    Some(Dotenv.load())
  } catch {
    case _: DotenvException =>
      None
  }

  private[bdw] def getEnv(key: String): Option[String] = {
    val envKey = key.replace('.', '_').toUpperCase(java.util.Locale.ROOT)

    // 优先从 .env 文件中读取，如果不存在 .env 或未找到，再查系统环境变量
    dotenv.flatMap(d => Option(d.get(envKey)))
      .orElse(sys.env.get(envKey))
  }

  def getString(key: String): String = {
    getEnv(key).getOrElse {
      throw new RuntimeException(s"Config key not found: $key (env: ${key.replace('.', '_').toUpperCase(java.util.Locale.ROOT)})")
    }
  }

  def getInt(key: String): Int = {
    getEnv(key).map(_.toInt).getOrElse {
      throw new RuntimeException(s"Config key not found: $key (env: ${key.replace('.', '_').toUpperCase(java.util.Locale.ROOT)})")
    }
  }

  def getSeqString(key: String): Seq[String] = {
    getEnv(key).map(_.split(",").map(_.trim).toSeq).getOrElse {
      throw new RuntimeException(s"Config key not found: $key (env: ${key.replace('.', '_').toUpperCase(java.util.Locale.ROOT)})")
    }
  }
}
