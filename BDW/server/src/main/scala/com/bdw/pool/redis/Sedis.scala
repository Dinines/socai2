package com.bdw.pool.redis

import com.bdw.config.BConfig
import com.bdw.pool.redis.JedisPool.getRedisConnection
import org.apache.logging.log4j.LogManager
import redis.clients.jedis._
import redis.clients.jedis.params.SetParams

import scala.util.control.NonFatal

object JedisPool {
  val log = LogManager.getLogger(this.getClass)
  private val redisAddr: String = BConfig.redis_addr
  private val redisPort: Int = BConfig.redis_port
  private val redisPassword: String = BConfig.redis_password

  private val jedisPoolConfig = new JedisPoolConfig()
  jedisPoolConfig.setMaxIdle(20)
  jedisPoolConfig.setMaxTotal(400)
  jedisPoolConfig.setTestOnBorrow(true)
  jedisPoolConfig.setTestWhileIdle(true)
  jedisPoolConfig.setTestOnReturn(true)
  jedisPoolConfig.setBlockWhenExhausted(true)
  private val jedisPool = new JedisPool(jedisPoolConfig, redisAddr, redisPort, 2000, redisPassword)

  def getRedisConnection(): Option[Jedis] = {
    try {
      val rt = jedisPool.getResource
      rt.select(BConfig.redisDatabase)
      Some(rt)
    } catch {
      case NonFatal(e) =>
        log.error("Redis getRedisConnection failed: " + e.getClass.getSimpleName)
        None
    }
  }

  def returnRedisResource(jedis: Jedis) = {
    jedisPool.returnResource(jedis)
  }

  def ExitRedisPool() = {
    jedisPool.close()
  }
}

object Sedis {
  val log = LogManager.getLogger(this.getClass)
}

class Sedis extends AutoCloseable {

  private val rmScript =
    """if redis.call("get", KEYS[1]) == ARGV[1]
      |then
      | return redis.call("del", KEYS[1])
      |else
      | return 0
      |end
      |""".stripMargin

  override def close(): Unit = {
  }

  def flush_db(): Unit = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.flushDB()
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis flush_db failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>
        false
    }
  }

  def rmDiskLock(key: String, value: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {

        try {
          val res = jedis.eval(rmScript,
            1, key, value
          )

          res match {
            case t if t == "OK" => true
            case _ => false
          }
        } catch {
          case NonFatal(e) => {

            Sedis.log.error("Redis rmDiskLock failed: " + e.getClass.getSimpleName)
            false
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def getDistLock(key: String, value: String, secondsToExpire: Long = 10L): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {

          val res = jedis.set(key, value, new SetParams().nx().ex(secondsToExpire))

          res match {
            case t if t == "OK" => true
            case _ => false
          }
        } catch {
          case NonFatal(e) => {

            Sedis.log.error("Redis getDistLock failed: " + e.getClass.getSimpleName)
            false
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def del(key: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.del(key)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis del failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>
        false
    }
  }

  def set_nx_ex(key: String, value: String, ex: Int = 86400): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.set(key, value, new SetParams().nx().ex(ex))
          res match {
            case t if t == "OK" => true
            case _ => false
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis set_nx_ex failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>
        false
    }
  }

  def set_ex(key: String, value: String, ex: Int = 86400): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.set(key, value, new SetParams().ex(ex))
          res match {
            case t if t == "OK" => true
            case _ => false
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis set_ex failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>
        false
    }
  }

  def set(key: String, value: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.set(key, value)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis set failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>
        false
    }
  }

  def hlen(name: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.hlen(name)
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis hlen failed: " + e.getClass.getSimpleName)
            0
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>

        0
    }
  }

  def hset(name: String, key: String, value: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.hset(name, key, value)
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis hset failed: " + e.getClass.getSimpleName)
            0
          }
        }
        finally {
          jedis.close()
        }
      }
      case None =>

        0
    }
  }

  import scala.collection.JavaConverters._

  def hmset(name: String, key_value: Map[String, String]): String = {
    if (key_value.isEmpty) return ""
    getRedisConnection match {
      case Some(jedis) =>
        try {
          jedis.hmset(name, key_value.asJava)
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis hmset failed: " + e.getClass.getSimpleName)
            "xx"
          }
        }
        finally {
          jedis.close()
        }
      case None =>

        "xxx"
    }
  }

  def hexist(name: String, key: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) =>
        try {
          jedis.hexists(name, key)
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis hexist failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      case None =>

        false
    }
  }

  def hget(name: String, key: String): String = {
    getRedisConnection match {
      case Some(jedis) =>
        try {
          jedis.hget(name, key)
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis hget failed: " + e.getClass.getSimpleName)
            "empty"
          }
        }
        finally {
          jedis.close()
        }
      case None =>

        "empty"
    }
  }

  def ttl(key: String) = {

    getRedisConnection match {
      case Some(jedis) => {
        try {
          val rt = jedis.ttl(key)
          rt.toInt
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis ttl failed: " + e.getClass.getSimpleName)
            10086
          }
        }
        finally {
          jedis.close()
        }
      }
      case None => 10086
    }
  }

  def sAdd(key: String, value: String) = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.sadd(key, value)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sAdd failed: " + e.getClass.getSimpleName)
            true
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def sMAdd(key: String, value: Seq[String]): Boolean = {
    if (value.isEmpty) return true
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.sadd(key, value: _*)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sMAdd failed: " + e.getClass.getSimpleName)
            true
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def sPop(key: String): Option[String] = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = Option(jedis.spop(key))
          res
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sPop failed: " + e.getClass.getSimpleName)
            None
          }
        } finally {
          jedis.close()
        }
      }
      case None => None
    }
  }

  def sUnionStore(destKey: String, srcKey: String) = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.sunionstore(destKey, srcKey)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sUnionStore failed: " + e.getClass.getSimpleName)
            true
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def sRemove(key: String, value: String) = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.srem(key, value)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sRemove failed: " + e.getClass.getSimpleName)
            true
          }
        } finally {
          jedis.close()
        }
      }
      case None => false
    }
  }

  def sCompare(key1: String, key2: String) = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.sdiff(key1, key2).asScala
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sCompare failed: " + e.getClass.getSimpleName)
            Set.empty[String]
          }
        } finally {
          jedis.close()
        }
      }
      case None => Set.empty[String]
    }
  }

  def sIsMember(key: String, value: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {

        try {
          val res = jedis.sismember(key, value)
          res
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis sIsMember failed: " + e.getClass.getSimpleName)
            false
          }
        }
        finally {
          jedis.close()
        }
      }
      case None => {
        false
      }
    }
  }

  def incrBy(key: String, element: Long) = {
    getRedisConnection match {
      case Some(jedis) =>
        try {
          jedis.incrBy(key, element) match {
            case t if t == null => {

              None
            }
            case t: Long => {

              Some(t.toLong)
            }
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis incrBy failed: " + e.getClass.getSimpleName)
            None
          }
        } finally {
          jedis.close()
        }
      case None => {
        None
      }
    }
  }

  def get(key: String): Option[String] = {

    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.get(key) match {
            case t if t == null => {

              None
            }
            case t: String => {

              Some(t)
            }
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis get failed: " + e.getClass.getSimpleName)
            None
          }
        } finally {
          jedis.close()
        }
      }
      case None => {
        None
      }
    }
  }

  def zSetAdd(sorted_set_key: String, value: Double, key: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.zadd(sorted_set_key, value, key)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetAdd failed: " + e.getClass.getSimpleName)
            false
          }
        } finally {
          jedis.close()
        }
      }
      case None => {
        false
      }
    }
  }

  def zSetIncrBy(sorted_set_key: String, value: Double, key: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          jedis.zincrby(sorted_set_key, value, key)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetIncrBy failed: " + e.getClass.getSimpleName)
            false
          }
        } finally {
          jedis.close()
        }
      }
      case None => {
        false
      }
    }
  }

  def zSetRemove(sorted_set_key: String, key: String): Boolean = {
    getRedisConnection match {
      case Some(jedis) => {

        try {
          jedis.zrem(sorted_set_key, key)
          true
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetRemove failed: " + e.getClass.getSimpleName)
            false
          }
        } finally {
          jedis.close()
        }
      }
      case None => {
        false
      }
    }
  }

  def zSetRange(sorted_set_key: String, min: Long, max: Long): Set[String] = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zrange(sorted_set_key, min, max).asScala

          res.toSet
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetRange failed: " + e.getClass.getSimpleName)
            Set.empty[String]
          }
        } finally {
          jedis.close()
        }
      }

      case None => Set.empty[String]
    }
  }

  def zCount(sorted_set_key: String): Int = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zcount(sorted_set_key, -1, 10)

          res.toInt
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zCount failed: " + e.getClass.getSimpleName)
            -1
          }
        }
        finally {
          jedis.close()
        }
      }
      case None => {
        -1
      }
    }
  }

  def zSetScore(sorted_set_key: String, key: String): Double = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zscore(sorted_set_key, key)
          if (res == null) {
            0
          }
          else {
            res
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetScore failed: " + e.getClass.getSimpleName)
            0
          }
        }
        finally {
          jedis.close()
        }
      }
      case None => 0
    }
  }

  def zSetRank(sorted_set_key: String, key: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zrank(sorted_set_key, key)
          if (res == null) {
            -1
          }
          else {
            res
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetRank failed: " + e.getClass.getSimpleName)
            -1
          }
        } finally {
          jedis.close()
        }
      }
      case None => {
        -1
      }
    }
  }

  def zSetCard(key: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zcard(key)

          res
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetCard failed: " + e.getClass.getSimpleName)
            -1L
          }
        } finally {
          jedis.close()
        }
      }
      case None => -1L
    }
  }

  def zSetPriorityRank(sorted_set_key: String, key: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.zrank(sorted_set_key, key)
          if (res == null) {
            10L
          }
          else {
            res
          }
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis zSetPriorityRank failed: " + e.getClass.getSimpleName)
            10L
          }
        } finally {
          jedis.close()
        }
      }
      case None => 10L
    }
  }

  def setCard(key: String): Long = {
    getRedisConnection match {
      case Some(jedis) => {
        try {
          val res = jedis.scard(key)

          res
        } catch {

          case NonFatal(e) => {

            Sedis.log.error("Redis setCard failed: " + e.getClass.getSimpleName)
            -1L
          }
        } finally {
          jedis.close()
        }
      }
      case None => -2L
    }
  }
}
