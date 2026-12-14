#!/usr/bin/env Rscript

# Бэкенд русского приложения. Все расчёты выполняются штатными функциями RGCxGC.

library_candidates <- c(
  Sys.getenv("R_LIBS_USER", unset = ""),
  file.path(getwd(), "r-library"),
  file.path(getwd(), ".r-library")
)
library_candidates <- library_candidates[nzchar(library_candidates) & dir.exists(library_candidates)]
if (length(library_candidates)) {
  .libPaths(c(vapply(library_candidates, normalizePath, character(1)), .libPaths()))
}

parse_args <- function(args) {
  result <- list()
  i <- 1
  while (i <= length(args)) {
    key <- sub("^--", "", args[[i]])
    if (i == length(args) || startsWith(args[[i + 1]], "--")) {
      result[[key]] <- TRUE
      i <- i + 1
    } else {
      result[[key]] <- args[[i + 1]]
      i <- i + 2
    }
  }
  result
}

as_flag <- function(x, default = FALSE) {
  if (is.null(x)) return(default)
  tolower(as.character(x)) %in% c("1", "true", "yes", "да")
}

need <- function(opts, key) {
  if (is.null(opts[[key]]) || !nzchar(opts[[key]])) stop(paste("Не указан параметр", key))
  opts[[key]]
}

safe_name <- function(x) gsub("[^[:alnum:]_-]+", "_", x)

save_chrom <- function(object, filename, title, levels = 100) {
  png(filename, width = 1800, height = 950, res = 150)
  labx <- round(seq(object@time[1], object@time[2], length.out = 5), 2)
  laby <- round(seq(object@mod_time[1], object@mod_time[2], length.out = 5), 2)
  graphics::filled.contour(
    t(object@chromatogram),
    nlevels = levels,
    color.palette = colorRamps::matlab.like2,
    main = title,
    xlab = "Время удерживания RT1, мин",
    ylab = "Время удерживания RT2, с",
    plot.axes = {
      graphics::axis(1, at = seq(0, 1, length.out = 5), labels = labx)
      graphics::axis(2, at = seq(0, 1, length.out = 5), labels = laby)
    }
  )
  dev.off()
}

preprocess <- function(path, mod_time, baseline, smooth, penalty, lambda, min_int, dephase) {
  object <- read_chrom(path, mod_time = mod_time, verbose = FALSE)
  if (!is.na(dephase) && dephase != 0) object <- dephase_chrom(object, dephase)
  if (baseline) object <- baseline_corr(object)
  if (smooth) object <- wsmooth(object, penalty = penalty, lambda = lambda, min_int = min_int)
  object
}

if (!requireNamespace("RGCxGC", quietly = TRUE)) {
  stop("Пакет RGCxGC не установлен. Установите RGCxGC и повторите запуск.")
}
if (!requireNamespace("colorRamps", quietly = TRUE)) stop("Пакет colorRamps не установлен")
suppressPackageStartupMessages(library(RGCxGC))

opts <- parse_args(commandArgs(trailingOnly = TRUE))
mode <- need(opts, "mode")
output <- normalizePath(need(opts, "output"), mustWork = FALSE)
dir.create(output, recursive = TRUE, showWarnings = FALSE)
mod_time <- as.numeric(if (is.null(opts[["mod-time"]])) "5" else opts[["mod-time"]])
levels <- as.integer(if (is.null(opts[["levels"]])) "100" else opts[["levels"]])
baseline <- as_flag(opts[["baseline"]])
smooth <- as_flag(opts[["smooth"]])
penalty <- as.integer(if (is.null(opts[["penalty"]])) "2" else opts[["penalty"]])
lambda <- as.numeric(if (is.null(opts[["lambda"]])) "10" else opts[["lambda"]])
min_int <- as.numeric(if (is.null(opts[["min-int"]])) "0" else opts[["min-int"]])
dephase <- as.numeric(if (is.null(opts[["dephase"]])) "0" else opts[["dephase"]])

if (mode == "single") {
  input <- normalizePath(need(opts, "input"), mustWork = TRUE)
  raw <- read_chrom(input, mod_time = mod_time, verbose = FALSE)
  save_chrom(raw, file.path(output, "01_raw_chromatogram.png"), "Исходная двумерная хроматограмма", levels)
  write.csv(raw@chromatogram, file.path(output, "01_raw_chromatogram.csv"), row.names = FALSE)
  current <- raw
  step <- 2
  if (!is.na(dephase) && dephase != 0) {
    current <- dephase_chrom(current, dephase)
    save_chrom(current, file.path(output, sprintf("%02d_dephased.png", step)), paste("Фазовая коррекция:", dephase, "%"), levels)
    step <- step + 1
  }
  if (baseline) {
    current <- baseline_corr(current)
    save_chrom(current, file.path(output, sprintf("%02d_baseline_corrected.png", step)), "После коррекции базовой линии", levels)
    step <- step + 1
  }
  if (smooth) {
    current <- wsmooth(current, penalty = penalty, lambda = lambda, min_int = min_int)
    save_chrom(current, file.path(output, sprintf("%02d_whittaker_smoothed.png", step)), paste("Whittaker-сглаживание: penalty =", penalty, ", lambda =", lambda), levels)
  }
  write.csv(current@chromatogram, file.path(output, "processed_chromatogram.csv"), row.names = FALSE)
  saveRDS(current, file.path(output, "processed_chromatogram.rds"))
  parameters <- data.frame(
    parameter = c("input", "modulation_time_s", "dephase_percent", "baseline", "smooth", "penalty", "lambda", "min_int"),
    value = c(input, mod_time, dephase, baseline, smooth, penalty, lambda, min_int)
  )
  write.csv(parameters, file.path(output, "parameters.csv"), row.names = FALSE)
  cat("Готово. Предобработка сохранена:", output, "\n")
} else if (mode == "batch") {
  manifest_path <- normalizePath(need(opts, "manifest"), mustWork = TRUE)
  manifest <- read.csv(manifest_path, stringsAsFactors = FALSE, check.names = FALSE)
  if (!all(c("name", "path", "group") %in% names(manifest))) stop("Манифест должен содержать name, path, group")
  if (nrow(manifest) < 2) stop("Для пакетного анализа нужно минимум два образца")
  objects <- lapply(manifest$path, function(path) preprocess(path, mod_time, baseline, smooth, penalty, lambda, min_int, dephase))
  names(objects) <- make.unique(ifelse(nzchar(manifest$name), manifest$name, basename(manifest$path)))
  for (i in seq_along(objects)) {
    save_chrom(objects[[i]], file.path(output, paste0("processed_", safe_name(names(objects)[i]), ".png")), paste("Обработан:", names(objects)[i]), levels)
  }
  align <- as_flag(opts[["align"]])
  if (align) {
    reference_mode <- if (is.null(opts[["reference-mode"]])) "first" else opts[["reference-mode"]]
    if (!(reference_mode %in% c("first", "mean", "max", "min"))) stop("Неизвестный способ построения опорной карты")
    seg <- as.integer(strsplit(if (is.null(opts[["segments"]])) "10,40" else opts[["segments"]], ",")[[1]])
    warp <- as.integer(strsplit(if (is.null(opts[["max-warp"]])) "1,8" else opts[["max-warp"]], ",")[[1]])
    if (reference_mode == "first") {
      reference <- objects[[1]]
      samples <- objects[-1]
      if (length(samples) == 1) {
        samples[[2]] <- samples[[1]]
        names(samples)[2] <- paste0(names(samples)[1], "_technical_copy")
        aligned <- batch_2DCOW(reference, samples, seg, warp, add_ref = TRUE)
        aligned@Batch_2DCOW <- aligned@Batch_2DCOW[-length(aligned@Batch_2DCOW)]
      } else {
        aligned <- batch_2DCOW(reference, samples, seg, warp, add_ref = TRUE)
      }
    } else {
      temporary_joined <- new("joined_chrom")
      temporary_joined@chromatograms <- lapply(objects, function(x) x@chromatogram)
      temporary_joined@time <- objects[[1]]@time
      temporary_joined@mod_time <- objects[[1]]@mod_time
      reference <- reference_chrom(temporary_joined, stat = reference_mode)
      samples <- objects
      aligned <- batch_2DCOW(reference, samples, seg, warp, add_ref = FALSE)
    }
    matrices <- aligned@Batch_2DCOW
    names(matrices) <- names(objects)
    save_chrom(reference, file.path(output, paste0("alignment_reference_", reference_mode, ".png")), paste("Опорная карта:", reference_mode), levels)
    saveRDS(aligned, file.path(output, "aligned_batch.rds"))
  } else {
    matrices <- lapply(objects, function(x) x@chromatogram)
  }
  names(matrices) <- names(objects)
  if (length(unique(vapply(matrices, function(x) paste(dim(x), collapse = "x"), character(1)))) != 1) stop("Размеры хроматограмм различаются; перед MPCA требуется согласовать сетки")
  joined <- new("joined_chrom")
  joined@chromatograms <- matrices
  joined@time <- objects[[1]]@time
  joined@mod_time <- objects[[1]]@mod_time
  metadata <- data.frame(Names = names(matrices), Group = manifest$group[match(names(matrices), names(objects))], stringsAsFactors = FALSE)
  joined@groups <- metadata
  write.csv(unfold_chrom(joined)$chromatogram, file.path(output, "unfolded_chromatograms.csv"))
  saveRDS(joined, file.path(output, "joined_chromatograms.rds"))
  if (as_flag(opts[["mpca"]], TRUE)) {
    npcs <- as.integer(if (is.null(opts[["npcs"]])) "3" else opts[["npcs"]])
    model <- m_prcomp(joined, center = as_flag(opts[["center"]], TRUE), scale = as_flag(opts[["scale"]]), npcs = npcs)
    score_table <- scores(model)
    write.csv(score_table, file.path(output, "mpca_scores.csv"), row.names = FALSE)
    capture.output(print_mpca(model), file = file.path(output, "mpca_summary.txt"))
    saveRDS(model, file.path(output, "mpca_model.rds"))
    png(file.path(output, "mpca_scores_PC1_PC2.png"), width = 1400, height = 1000, res = 150)
    graphics::plot.default(model@scores[, 1], model@scores[, 2], pch = 19, col = as.integer(as.factor(metadata$Group)), xlab = "PC1", ylab = "PC2", main = "MPCA: счёты PC1 и PC2")
    text(model@scores[, 1], model@scores[, 2], labels = rownames(model@scores), pos = 3, cex = 0.8)
    legend("topright", legend = levels(as.factor(metadata$Group)), col = seq_along(levels(as.factor(metadata$Group))), pch = 19)
    dev.off()
    for (pc in seq_len(min(npcs, 3))) {
      png(file.path(output, sprintf("mpca_loading_PC%d.png", pc)), width = 1800, height = 950, res = 150)
      plot_loading(model, type = "b", pc = pc, color.palette = colorRamps::matlab.like2, main = paste("Нагрузки MPCA, PC", pc))
      dev.off()
    }
  }
  write.csv(manifest, file.path(output, "batch_manifest.csv"), row.names = FALSE)
  cat("Готово. Пакетный анализ сохранён:", output, "\n")
} else {
  stop(paste("Неизвестный режим:", mode))
}
