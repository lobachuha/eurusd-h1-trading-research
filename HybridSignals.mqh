#ifndef HYBRID_SIGNALS_MQH
#define HYBRID_SIGNALS_MQH
// mode: 0 trend only, 1 range only, 2 combined. Values are closed bars.
int Signal(double adx, double close_now, double ema, double rsi_prev,
           double rsi_now, double close_prev, double close_current,
           double lower_prev, double upper_prev, int mode,
           double lower_now = 0.0, double upper_now = 0.0)
{
   if(mode != 1 && adx > 25.0) {
      if(close_now > ema && rsi_prev <= 50.0 && rsi_now > 50.0) return 1;
      if(close_now < ema && rsi_prev >= 50.0 && rsi_now < 50.0) return -1;
   }
   if(mode != 0 && adx < 20.0) {
      if(lower_now == 0.0) lower_now = lower_prev;
      if(upper_now == 0.0) upper_now = upper_prev;
      if(close_prev < lower_prev && rsi_prev < 30.0 && close_current >= lower_now && close_current <= upper_now) return 1;
      if(close_prev > upper_prev && rsi_prev > 70.0 && close_current <= upper_now && close_current >= lower_now) return -1;
   }
   return 0;
}
#endif
