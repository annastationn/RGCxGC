#!/usr/bin/env Rscript

local_library <- file.path(getwd(), ".r-library")
dir.create(local_library, recursive = TRUE, showWarnings = FALSE)
.libPaths(c(normalizePath(local_library), .libPaths()))

required <- c("RNetCDF", "ptw", "colorRamps", "Rdpack")
local_installed <- rownames(installed.packages(lib.loc = normalizePath(local_library)))
missing <- setdiff(required, local_installed)
if (length(missing)) {
  cat("Устанавливаются R-пакеты:", paste(missing, collapse = ", "), "\n")
  install.packages(missing, repos = "https://cloud.r-project.org", lib = normalizePath(local_library), dependencies = NA)
}

cat("Устанавливается локальная версия RGCxGC...\n")
install.packages(".", repos = NULL, type = "source", lib = normalizePath(local_library))

ok <- vapply(c(required, "RGCxGC"), requireNamespace, logical(1), quietly = TRUE)
if (!all(ok)) stop("Не удалось установить: ", paste(names(ok)[!ok], collapse = ", "))
cat("R-компоненты приложения установлены.\n")
