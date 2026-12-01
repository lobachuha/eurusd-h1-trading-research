#ifndef EXPERIMENT_SIGNALS_MQH
#define EXPERIMENT_SIGNALS_MQH
bool RangeGate(double adx, bool use_adx) { return !use_adx || adx < 20.0; }
int TrendDirection(double close1, double ema200, double sma50, bool two_ma)
{
   double fast=two_ma ? sma50 : close1;
   if(fast>ema200) return 1;
   if(fast<ema200) return -1;
   return 0;
}
bool MeanExit(int direction,double close1,double middle)
{
   return (direction==1 && close1>=middle) || (direction==-1 && close1<=middle);
}
#endif
