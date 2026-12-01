#ifndef HYBRID_MACD_SIGNALS_MQH
#define HYBRID_MACD_SIGNALS_MQH

#ifdef __MQL5__
   #define HYBRID_FLOOR(value) MathFloor(value)
   #define HYBRID_IS_VALID(value) MathIsValidNumber(value)
#else
   #include <cmath>
   #define HYBRID_FLOOR(value) std::floor(value)
   #define HYBRID_IS_VALID(value) std::isfinite(value)
#endif

enum MarketRegime { REGIME_NONE=0, REGIME_TREND=1, REGIME_RANGE=2 };
enum ResearchMode { RESEARCH_HYBRID=0, RESEARCH_TREND_ONLY=1, RESEARCH_RANGE_ONLY=2 };
enum ResearchVariant { RESEARCH_BASELINE=0, RESEARCH_TREND_MOMENTUM=1,
                       RESEARCH_RANGE_NO_MACD=2, RESEARCH_TREND_H4_CONFIRM=3,
                       RESEARCH_TREND_PULLBACK=4 };

bool ResearchModeAllows(int mode, MarketRegime regime)
{
   if(mode<RESEARCH_HYBRID || mode>RESEARCH_RANGE_ONLY) return false;
   if(regime==REGIME_NONE) return false;
   if(mode==RESEARCH_HYBRID) return true;
   if(mode==RESEARCH_TREND_ONLY) return regime==REGIME_TREND;
   return regime==REGIME_RANGE;
}

bool ValidResearchSettings(int mode, int variant)
{
   return mode>=RESEARCH_HYBRID && mode<=RESEARCH_RANGE_ONLY &&
          variant>=RESEARCH_BASELINE && variant<=RESEARCH_TREND_PULLBACK;
}

MarketRegime ClassifyRegime(double adx, double trend_min, double range_max)
{
   if(adx > trend_min) return REGIME_TREND;
   if(adx < range_max) return REGIME_RANGE;
   return REGIME_NONE;
}

int TrendSignal(double close1, double ema1, double adx, double plus_di,
                double minus_di, double macd1, double signal1,
                double macd2, double signal2, double trend_min)
{
   if(adx <= trend_min) return 0;

   bool crossed_up=(macd1 > signal1 && macd2 <= signal2);
   bool crossed_down=(macd1 < signal1 && macd2 >= signal2);

   if(close1 > ema1 && plus_di > minus_di && crossed_up) return 1;
   if(close1 < ema1 && minus_di > plus_di && crossed_down) return -1;
   return 0;
}

int TrendMomentumSignal(double close1, double ema1, double adx, double plus_di,
                        double minus_di, double macd1, double signal1,
                        double macd2, double signal2, double trend_min)
{
   if(adx<=trend_min) return 0;

   double histogram1=macd1-signal1;
   double histogram2=macd2-signal2;
   bool rising_positive=(histogram1>0.0 && histogram1>histogram2);
   bool falling_negative=(histogram1<0.0 && histogram1<histogram2);

   if(close1>ema1 && plus_di>minus_di && rising_positive) return 1;
   if(close1<ema1 && minus_di>plus_di && falling_negative) return -1;
   return 0;
}

bool HigherTimeframeTrendAllows(int direction,double h4_close1,
                                double h4_ema1,double h4_ema2)
{
   if(direction==0 || !HYBRID_IS_VALID(h4_close1) ||
      !HYBRID_IS_VALID(h4_ema1) || !HYBRID_IS_VALID(h4_ema2) ||
      h4_close1<=0.0 || h4_ema1<=0.0 || h4_ema2<=0.0) return false;
   if(direction>0) return h4_close1>h4_ema1 && h4_ema1>h4_ema2;
   return h4_close1<h4_ema1 && h4_ema1<h4_ema2;
}

int TrendPullbackSignal(double close1,double close2,double ema1,
                        double middle1,double middle2,double adx,
                        double plus_di,double minus_di,double macd1,
                        double signal1,double trend_min)
{
   if(adx<=trend_min) return 0;

   bool bullish_reclaim=(close2<=middle2 && close1>middle1 && macd1>signal1);
   bool bearish_reclaim=(close2>=middle2 && close1<middle1 && macd1<signal1);
   if(close1>ema1 && plus_di>minus_di && bullish_reclaim) return 1;
   if(close1<ema1 && minus_di>plus_di && bearish_reclaim) return -1;
   return 0;
}

int RangeSignal(double adx, double close2, double lower2, double upper2,
                double rsi2, double close1, double lower1, double upper1,
                double macd1, double signal1, double macd2, double signal2,
                double range_max, double rsi_low, double rsi_high)
{
   if(adx >= range_max) return 0;

   double histogram1=macd1-signal1;
   double histogram2=macd2-signal2;
   bool close_inside=(close1 >= lower1 && close1 <= upper1);

   if(close2 < lower2 && rsi2 < rsi_low && close_inside && histogram1 > histogram2) return 1;
   if(close2 > upper2 && rsi2 > rsi_high && close_inside && histogram1 < histogram2) return -1;
   return 0;
}

int RangeSignalNoMacd(double adx, double close2, double lower2, double upper2,
                      double rsi2, double close1, double lower1, double upper1,
                      double range_max, double rsi_low, double rsi_high)
{
   if(adx>=range_max) return 0;

   bool close_inside=(close1>=lower1 && close1<=upper1);
   if(close2<lower2 && rsi2<rsi_low && close_inside) return 1;
   if(close2>upper2 && rsi2>rsi_high && close_inside) return -1;
   return 0;
}

double VolumeFromRisk(double budget, double loss_per_lot, double commission_per_lot,
                      double volume_min, double volume_max, double volume_step)
{
   if(budget <= 0.0 || loss_per_lot <= 0.0 || commission_per_lot < 0.0 ||
      volume_min <= 0.0 || volume_max < volume_min || volume_step <= 0.0) return 0.0;

   double cost_per_lot=loss_per_lot+commission_per_lot;
   if(cost_per_lot <= 0.0) return 0.0;

   double volume=budget/cost_per_lot;
   if(volume > volume_max) volume=volume_max;
   volume=HYBRID_FLOOR(volume/volume_step)*volume_step;
   if(volume < volume_min) return 0.0;
   return volume;
}

bool RangeMeanExit(int direction, double close1, double middle1)
{
   return (direction == 1 && close1 >= middle1) ||
          (direction == -1 && close1 <= middle1);
}

bool ValidParameters(int ema_period, int adx_period, int macd_fast, int macd_slow,
                     int macd_signal, int bands_period, double bands_deviation,
                     int rsi_period, double rsi_low, double rsi_high,
                     int atr_period, double trend_min, double range_max,
                     double risk_percent, double stop_atr, double commission_per_lot)
{
   if(ema_period < 2 || adx_period < 2 || macd_fast < 1 || macd_slow <= macd_fast ||
      macd_signal < 1 || bands_period < 2 || bands_deviation <= 0.0 ||
      rsi_period < 2 || rsi_low <= 0.0 || rsi_high >= 100.0 || rsi_low >= rsi_high ||
      atr_period < 2 || range_max <= 0.0 || trend_min <= range_max ||
      risk_percent <= 0.0 || risk_percent > 5.0 || stop_atr <= 0.0 ||
      commission_per_lot < 0.0) return false;
   return true;
}

#undef HYBRID_FLOOR
#undef HYBRID_IS_VALID

#endif
