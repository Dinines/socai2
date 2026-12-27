package com.bdw.application

import scala.collection.mutable
import scala.util.{Failure, Success, Try}

private[application] final class KernelSymbolListUnavailable(cause: Throwable)
  extends IllegalStateException("Kernel symbol list unavailable", cause)

private[application] trait InvestigationChecks { self: InvestigationTasks =>
  private def processId(value: String): Option[Int] =
    if (value.matches("[0-9]+")) Try(value.toInt).toOption.filter(_ > 0) else None

  private def positiveRss(value: String): Boolean =
    value.matches("[+]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?") &&
      Try(value.toFloat).toOption.exists(rss => java.lang.Float.isFinite(rss) && rss > 0)

  def getCheckSupProcessAlertAttry(ix: String): Array[AlertAbstract] = {
    if (ix.length < 10) return Array.empty[AlertAbstract]
    val hits = mutable.LinkedHashSet.empty[AlertAbstract]
    for (line <- ix.split("\n")) {
      val fields = line.trim.split("\\s+")
      val command = fields.length - (if (line.trim.endsWith(")")) 2 else 1)
      if (command >= 2) {
        processId(fields(1)).foreach(pid => hits += AlertAbstract(fields(0), pid, fields(command)))
      }
    }
    hits.toArray
  }

  def getBracketedProcessAlertAttry(ix: String): Array[AlertAbstract] = {
    val hits = mutable.LinkedHashSet.empty[AlertAbstract]
    for (line <- ix.split("\n")) {
      val fields = line.trim.split("\\s+")
      if (fields.length >= 4 && fields(3).contains("[") && fields(3).contains("]") &&
          positiveRss(fields(2))) {
        processId(fields(0)).foreach(pid => hits += AlertAbstract(fields(3), pid, fields(3)))
      }
    }
    hits.toArray
  }

  private val moduleName = "[A-Za-z0-9_][A-Za-z0-9_.-]*".r
  private val moduleKey = "(?:[0-9A-Fa-f]{2})+|[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2})+".r

  private def moduleLines(section: String): Array[String] =
    section.stripSuffix("\n").stripSuffix("\r").split("\\r?\\n", -1).map(_.trim)

  private def normalizedModuleKey(key: String): String =
    key.replace(":", "").toLowerCase(java.util.Locale.ROOT)

  def getKernelModuleAlertAttry(ix: String): Array[String] = {
    if (ix == null) return Array.empty[String]
    val separator = ix.indexOf("####")
    val payload = if (separator < 0) ix else ix.substring(0, separator)
    val sections = payload.split("----", -1)
    if (sections.length != 3) return Array.empty[String]

    val reference = moduleLines(sections(0))
    val names = moduleLines(sections(1))
    val keys = moduleLines(sections(2))
    if (reference.length != 1 || reference.head.length <= 30 ||
        !moduleKey.pattern.matcher(reference.head).matches() ||
        names.length != keys.length || names.distinct.length != names.length ||
        !names.forall(name => moduleName.pattern.matcher(name).matches()) ||
        !keys.forall(key => moduleKey.pattern.matcher(key).matches())) {
      return Array.empty[String]
    }

    val base_key = reference.head
    val normalizedReference = normalizedModuleKey(base_key)
    names.zip(keys).collect {
      case elem if normalizedModuleKey(elem._2) != normalizedReference =>
        s" kernel Module name: ${elem._1}, base sig_key: ${base_key}, curr sig_key: ${elem._2}"
    }
  }

  private val kernelSymbolsResult: Try[Set[String]] = Try {
    val stream = Option(getClass.getResourceAsStream("/kernel-symbols.txt"))
      .getOrElse(throw new IllegalStateException("Missing kernel symbol list"))
    val source = scala.io.Source.fromInputStream(stream, "UTF-8")
    val names = try source.getLines().toList finally source.close()
    require(names.nonEmpty && names.forall(_.matches("[A-Za-z_][A-Za-z0-9_]*")) &&
      names.distinct.size == names.size, "Invalid kernel symbol list")
    names.toSet
  }

  def getKernelSysCallAlertAttry(ix: String): Array[String] = {
    val kernelSymbols = kernelSymbolsResult match {
      case Success(names) => names
      case Failure(cause) => throw new KernelSymbolListUnavailable(cause)
    }
    if (ix == null) return Array.empty[String]
    val sections = ix.split("(?m)^--raw--\\r?$", 2)
    val candidates = sections.head
    val complete = if (sections.length == 1 && !candidates.endsWith("\n") &&
        candidates.getBytes(java.nio.charset.StandardCharsets.UTF_8).length >= 80000) {
      candidates.substring(0, candidates.lastIndexOf('\n') + 1)
    } else candidates

    val symbol = "[0-9a-fA-F]+[ \\t]+[A-Za-z][ \\t]+([A-Za-z0-9_.$]+)(?:[ \\t]+\\[[A-Za-z0-9_.-]+\\])?".r
    complete.split("\\r?\\n").map(_.trim).distinct.collect {
      case elem @ symbol(name) if kernelSymbols.contains(name) =>
        s" kernel All Sys Calls name: ${elem}"
    }
  }

  def getBashrcAlertAttry(ix: String) = {

    val alertSet = mutable.Set.empty[String]
    val detect_ix = ix.split("----").head
    try {

      val sys_name = detect_ix.split("\n").map(t => t.strip().trim).filter(_.nonEmpty)

      for (elem <- sys_name) {

        alertSet.add(s"bashrc line : ${elem}")
      }
    } catch {
      case e: Exception =>
        logger.error("getBashrcAlertAttry failed: " + e.getClass.getSimpleName)
    }

    alertSet.toArray
  }
}
