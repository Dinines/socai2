package com.bdw.storage.redis

import com.bdw.pool.redis.JedisPool
import redis.clients.jedis.Jedis
import scala.collection.JavaConverters._

private[bdw] final case class RemoteKeys(ip: String, file: Option[String],
                                        ipIncident: Option[String], fileIncident: Option[String])

private[bdw] final class IncidentStore {
  private val ttlSeconds = 86400

  private def withRedis[A](operation: Jedis => A): A = {
    val jedis = JedisPool.getRedisConnection().getOrElse(throw new IllegalStateException("Redis unavailable"))
    try operation(jedis)
    finally jedis.close()
  }

  def readRemoteKeys(ip: String, file: Option[String]): RemoteKeys = withRedis { jedis =>
    val values = jedis.mget((ip :: file.toList): _*)
    RemoteKeys(ip, file, Option(values.get(0)), file.flatMap(_ => Option(values.get(1))))
  }

  def bindRemoteKeys(keys: RemoteKeys, primary: String): Unit = withRedis { jedis =>
    val names = keys.ip :: keys.file.toList
    val args = List(primary, keys.ipIncident.getOrElse(""), keys.fileIncident.getOrElse(""), ttlSeconds.toString)
    val result = jedis.eval(bindScript, names.asJava, args.asJava)
    if (result != java.lang.Long.valueOf(1L))
      throw new IllegalStateException("Incident mapping changed during alert processing")
  }

  // Check both observations before writing. Only the file that triggered a merge gets a fresh TTL.
  private val bindScript =
    """local ip, file = KEYS[1], KEYS[2]
      |local primary, oldIp, oldFile, ttl = ARGV[1], ARGV[2], ARGV[3], ARGV[4]
      |if (redis.call('GET', ip) or '') ~= oldIp then return 0 end
      |if file and (redis.call('GET', file) or '') ~= oldFile then return 0 end
      |
      |if oldIp == '' then redis.call('SET', ip, primary, 'EX', ttl) end
      |if not file then return 1 end
      |
      |local index = 'bdw:incident:keys:' .. primary
      |if oldFile ~= '' and oldFile ~= primary then
      |  local oldIndex = 'bdw:incident:keys:' .. oldFile
      |  for _, key in ipairs(redis.call('SMEMBERS', oldIndex)) do
      |    if key ~= file and redis.call('GET', key) == oldFile then
      |      redis.call('SET', key, primary, 'KEEPTTL')
      |      redis.call('SADD', index, key)
      |    end
      |  end
      |  redis.call('DEL', oldIndex)
      |end
      |if oldFile ~= primary then redis.call('SET', file, primary, 'EX', ttl) end
      |redis.call('SADD', index, ip, file)
      |redis.call('EXPIRE', index, ttl)
      |return 1
      |""".stripMargin
}
