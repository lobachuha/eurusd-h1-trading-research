#include <cassert>
#include <limits>
#include "../HybridMacdSignals.mqh"
double VolumeFromRisk(double budget, double loss_per_lot, double commission_per_lot,
                      double volume_min, double volume_max, double volume_step);
bool RangeMeanExit(int direction, double close1, double middle1);
bool ValidParameters(int ema_period, int adx_period, int macd_fast, int macd_slow,
                     int macd_signal, int bands_period, double bands_deviation,
                     int rsi_period, double rsi_low, double rsi_high,
                     int atr_period, double trend_min, double range_max,
                     double risk_percent, double stop_atr, double commission_per_lot);

static int range(double adx, double close2, double lower2, double upper2,
                 double rsi2, double close1, double lower1, double upper1,
                 double hist1, double hist2)
{
  return RangeSignal(adx, close2, lower2, upper2, rsi2, close1, lower1,
                     upper1, hist1, 0.0, hist2, 0.0, 20.0, 30.0, 70.0);
}

int main()
{
  assert(ResearchModeAllows(RESEARCH_HYBRID, REGIME_TREND));
  assert(ResearchModeAllows(RESEARCH_HYBRID, REGIME_RANGE));
  assert(!ResearchModeAllows(RESEARCH_HYBRID, REGIME_NONE));
  assert(ResearchModeAllows(RESEARCH_TREND_ONLY, REGIME_TREND));
  assert(!ResearchModeAllows(RESEARCH_TREND_ONLY, REGIME_RANGE));
  assert(ResearchModeAllows(RESEARCH_RANGE_ONLY, REGIME_RANGE));
  assert(!ResearchModeAllows(RESEARCH_RANGE_ONLY, REGIME_TREND));
  assert(!ResearchModeAllows(99, REGIME_TREND));
  assert(ValidResearchSettings(RESEARCH_HYBRID, RESEARCH_BASELINE));
  assert(ValidResearchSettings(RESEARCH_TREND_ONLY, RESEARCH_TREND_MOMENTUM));
  assert(ValidResearchSettings(RESEARCH_RANGE_ONLY, RESEARCH_RANGE_NO_MACD));
  assert(!ValidResearchSettings(99, RESEARCH_BASELINE));
  assert(!ValidResearchSettings(RESEARCH_HYBRID, 99));
  assert(ValidResearchSettings(RESEARCH_HYBRID, RESEARCH_TREND_H4_CONFIRM));
  assert(ValidResearchSettings(RESEARCH_HYBRID, RESEARCH_TREND_PULLBACK));

  assert(ClassifyRegime(19.99, 25.0, 20.0) == REGIME_RANGE);
  assert(ClassifyRegime(20.0, 25.0, 20.0) == REGIME_NONE);
  assert(ClassifyRegime(25.0, 25.0, 20.0) == REGIME_NONE);
  assert(ClassifyRegime(25.01, 25.0, 20.0) == REGIME_TREND);

  assert(TrendSignal(1.20, 1.10, 26.0, 30.0, 20.0,
                     -0.001, -0.002, -0.003, -0.002, 25.0) == 1);
  assert(TrendSignal(1.00, 1.10, 26.0, 10.0, 25.0,
                     -0.003, -0.002, -0.001, -0.002, 25.0) == -1);
  assert(TrendSignal(1.00, 1.10, 26.0, 30.0, 20.0,
                     -0.001, -0.002, -0.003, -0.002, 25.0) == 0);
  assert(TrendSignal(1.20, 1.10, 26.0, 20.0, 30.0,
                     -0.001, -0.002, -0.003, -0.002, 25.0) == 0);
  assert(TrendSignal(1.20, 1.10, 26.0, 30.0, 20.0,
                     -0.001, -0.002, -0.001, -0.002, 25.0) == 0);
  assert(TrendSignal(1.20, 1.10, 25.0, 30.0, 20.0,
                     -0.001, -0.002, -0.003, -0.002, 25.0) == 0);

  // Momentum variant enters on a strengthening histogram without requiring a crossover.
  assert(TrendMomentumSignal(1.20, 1.10, 26.0, 30.0, 20.0,
                             0.005, 0.002, 0.004, 0.002, 25.0) == 1);
  assert(TrendMomentumSignal(1.00, 1.10, 26.0, 10.0, 25.0,
                             -0.005, -0.002, -0.004, -0.002, 25.0) == -1);
  assert(TrendMomentumSignal(1.20, 1.10, 26.0, 30.0, 20.0,
                             -0.005, -0.002, -0.004, -0.002, 25.0) == 0);
  assert(TrendMomentumSignal(1.20, 1.10, 26.0, 20.0, 30.0,
                             0.005, 0.002, 0.004, 0.002, 25.0) == 0);
  assert(TrendMomentumSignal(1.20, 1.10, 25.0, 30.0, 20.0,
                             0.005, 0.002, 0.004, 0.002, 25.0) == 0);
  assert(TrendMomentumSignal(1.20, 1.10, 26.0, 30.0, 20.0,
                             0.002, 0.002, 0.001, 0.002, 25.0) == 0);

  // H4 confirmation accepts only a completed-bar direction and EMA slope matching the H1 signal.
  assert(HigherTimeframeTrendAllows(1, 1.20, 1.10, 1.05));
  assert(HigherTimeframeTrendAllows(-1, 1.00, 1.10, 1.15));
  assert(!HigherTimeframeTrendAllows(1, 1.00, 1.10, 1.05));
  assert(!HigherTimeframeTrendAllows(-1, 1.20, 1.10, 1.15));
  assert(!HigherTimeframeTrendAllows(1, 1.20, 1.10, 1.10));
  assert(!HigherTimeframeTrendAllows(-1, 1.00, 1.10, 1.10));
  assert(!HigherTimeframeTrendAllows(0, 1.20, 1.10, 1.05));
  assert(!HigherTimeframeTrendAllows(1, 0.0, 0.0, 0.0));
  assert(!HigherTimeframeTrendAllows(1, std::numeric_limits<double>::infinity(), 1.10, 1.05));
  assert(!HigherTimeframeTrendAllows(1, std::numeric_limits<double>::quiet_NaN(), 1.10, 1.05));

  // Pullback variant enters only after price reclaims the middle band in the trend direction.
  assert(TrendPullbackSignal(1.12, 1.09, 1.05, 1.08, 1.09,
                             26.0, 30.0, 20.0, 0.003, 0.001, 25.0) == 1);
  assert(TrendPullbackSignal(1.08, 1.11, 1.15, 1.12, 1.11,
                             26.0, 20.0, 30.0, -0.003, -0.001, 25.0) == -1);
  assert(TrendPullbackSignal(1.12, 1.09, 1.05, 1.08, 1.09,
                             25.0, 30.0, 20.0, 0.003, 0.001, 25.0) == 0);
  assert(TrendPullbackSignal(1.12, 1.09, 1.05, 1.08, 1.09,
                             26.0, 20.0, 30.0, 0.003, 0.001, 25.0) == 0);
  assert(TrendPullbackSignal(1.12, 1.09, 1.05, 1.08, 1.09,
                             26.0, 30.0, 20.0, 0.001, 0.003, 25.0) == 0);
  assert(TrendPullbackSignal(1.08, 1.09, 1.05, 1.08, 1.09,
                             26.0, 30.0, 20.0, 0.003, 0.001, 25.0) == 0);
  assert(TrendPullbackSignal(1.12, 1.10, 1.05, 1.08, 1.09,
                             26.0, 30.0, 20.0, 0.003, 0.001, 25.0) == 0);
  assert(TrendPullbackSignal(1.08, 1.11, 1.15, 1.12, 1.11,
                             26.0, 20.0, 30.0, -0.001, -0.003, 25.0) == 0);
  assert(TrendPullbackSignal(1.08, 1.10, 1.15, 1.12, 1.11,
                             26.0, 20.0, 30.0, -0.003, -0.001, 25.0) == 0);

  assert(range(19.0, 0.99, 1.00, 1.20, 29.0,
               1.01, 1.00, 1.20, -0.002, -0.004) == 1);
  assert(range(19.0, 1.21, 1.00, 1.20, 71.0,
               1.19, 1.00, 1.20, -0.004, -0.002) == -1);
  assert(range(20.0, 0.99, 1.00, 1.20, 29.0,
               1.01, 1.00, 1.20, -0.002, -0.004) == 0);
  assert(range(19.0, 1.00, 1.00, 1.20, 29.0,
               1.01, 1.00, 1.20, -0.002, -0.004) == 0);
  assert(range(19.0, 0.99, 1.00, 1.20, 30.0,
               1.01, 1.00, 1.20, -0.002, -0.004) == 0);
  assert(range(19.0, 0.99, 1.00, 1.20, 29.0,
               0.99, 1.00, 1.20, -0.002, -0.004) == 0);
  assert(range(19.0, 0.99, 1.00, 1.20, 29.0,
               1.01, 1.00, 1.20, -0.004, -0.002) == 0);

  assert(RangeSignalNoMacd(19.0, 0.99, 1.00, 1.20, 29.0,
                           1.01, 1.00, 1.20, 20.0, 30.0, 70.0) == 1);
  assert(RangeSignalNoMacd(19.0, 1.21, 1.00, 1.20, 71.0,
                           1.19, 1.00, 1.20, 20.0, 30.0, 70.0) == -1);
  assert(RangeSignalNoMacd(20.0, 0.99, 1.00, 1.20, 29.0,
                           1.01, 1.00, 1.20, 20.0, 30.0, 70.0) == 0);
  assert(RangeSignalNoMacd(19.0, 1.00, 1.00, 1.20, 29.0,
                           1.01, 1.00, 1.20, 20.0, 30.0, 70.0) == 0);
  assert(RangeSignalNoMacd(19.0, 0.99, 1.00, 1.20, 30.0,
                           1.01, 1.00, 1.20, 20.0, 30.0, 70.0) == 0);
  assert(RangeSignalNoMacd(19.0, 1.21, 1.00, 1.20, 70.0,
                           1.19, 1.00, 1.20, 20.0, 30.0, 70.0) == 0);

  assert(VolumeFromRisk(50.0, 100.0, 7.0, 0.01, 100.0, 0.01) == 0.46);
  assert(VolumeFromRisk(49.21999999893, 100.0, 7.0, 0.01, 100.0, 0.01) == 0.45);
  assert(VolumeFromRisk(10.0, 100.0, 7.0, 0.10, 100.0, 0.10) == 0.0);
  assert(VolumeFromRisk(1070.0, 100.0, 7.0, 0.10, 0.50, 0.10) == 0.50);
  assert(VolumeFromRisk(0.0, 100.0, 7.0, 0.01, 100.0, 0.01) == 0.0);
  assert(VolumeFromRisk(50.0, 0.0, 7.0, 0.01, 100.0, 0.01) == 0.0);
  assert(VolumeFromRisk(50.0, 100.0, -1.0, 0.01, 100.0, 0.01) == 0.0);
  assert(VolumeFromRisk(50.0, 100.0, 7.0, 0.01, 100.0, 0.0) == 0.0);

  assert(RangeMeanExit(1, 1.10, 1.10));
  assert(RangeMeanExit(1, 1.11, 1.10));
  assert(!RangeMeanExit(1, 1.09, 1.10));
  assert(RangeMeanExit(-1, 1.10, 1.10));
  assert(RangeMeanExit(-1, 1.09, 1.10));
  assert(!RangeMeanExit(-1, 1.11, 1.10));
  assert(!RangeMeanExit(0, 1.10, 1.10));

  assert(ValidParameters(200,14,12,26,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.5,1.5,7.0));
  assert(!ValidParameters(0,14,12,26,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.5,1.5,7.0));
  assert(!ValidParameters(200,14,26,12,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.5,1.5,7.0));
  assert(!ValidParameters(200,14,12,26,9,20,2.0,14,70.0,30.0,14,25.0,20.0,0.5,1.5,7.0));
  assert(!ValidParameters(200,14,12,26,9,20,2.0,14,30.0,70.0,14,20.0,20.0,0.5,1.5,7.0));
  assert(!ValidParameters(200,14,12,26,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.0,1.5,7.0));
  assert(!ValidParameters(200,14,12,26,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.5,0.0,7.0));
  assert(!ValidParameters(200,14,12,26,9,20,2.0,14,30.0,70.0,14,25.0,20.0,0.5,1.5,-1.0));
}
