# ConsentMesh Pre-Registered Mixed Models (R / lme4 Reference)
# STATUS: [PENDING] — confirm exact formulas, exclusions, and alpha against docs/execution_pack.md.
# WARNING: Run on SIMULATED data only until ethics approval and real data collection complete.

library(lme4)
library(emmeans)

args <- commandArgs(trailingOnly = TRUE)
input_csv <- ifelse(length(args) >= 1, args[1], "simulated_study_events.csv")
df <- read.csv(input_csv)
df <- subset(df, event_type == "decision")

if (!all(toupper(df$data_origin) == "SIMULATED")) {
  stop("Reference script currently guarded for SIMULATED data only. Update after IRB approval.")
}

df$condition <- factor(df$condition, levels = c("A", "B", "C"))
df$log_rt_ms <- log(pmax(df$reaction_time_ms, 1))

# 1. Seeded-error detection (seeded errors only)
m_det <- glmer(
  correct_detection ~ condition + position + (1 | participant_id),
  data = subset(df, seeded_error == TRUE),
  family = binomial(link = "logit")
)
print(summary(m_det))
print(pairs(emmeans(m_det, ~ condition), adjust = "holm"))

# 2. False-alarm rate (valid suggestions only)
m_fa <- glmer(
  false_alarm ~ condition + position + (1 | participant_id),
  data = subset(df, seeded_error == FALSE),
  family = binomial(link = "logit")
)
print(summary(m_fa))
print(pairs(emmeans(m_fa, ~ condition), adjust = "holm"))

# 3. Log reaction time
m_rt <- lmer(
  log_rt_ms ~ condition + position + (1 | participant_id),
  data = df,
  REML = FALSE
)
print(summary(m_rt))
print(pairs(emmeans(m_rt, ~ condition), adjust = "holm"))
