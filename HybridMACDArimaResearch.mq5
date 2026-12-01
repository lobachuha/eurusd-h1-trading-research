#property strict
#property version "1.00"
#property description "Tester-only hybrid MACD plus ARMA(1,1) signal-filter research EA."

#include <Trade/Trade.mqh>
#include "HybridMacdSignals.mqh"
#include "ArimaFilter.mqh"

input int EmaPeriod=200;
input int AdxPeriod=14;
input double TrendADXMin=25.0;
input double RangeADXMax=20.0;
input int MacdFast=12;
input int MacdSlow=26;
input int MacdSignal=9;
input int BandsPeriod=20;
input double BandsDeviation=2.0;
input int RsiPeriod=14;
input double RsiLow=30.0;
input double RsiHigh=70.0;
input int AtrPeriod=14;
input double StopATR=1.5;
input double TrendTargetR=2.0;
input double RiskPercent=0.5;
input double CommissionPerLot=7.0;
input ulong MagicNumber=2601102;
input ResearchMode ResearchModeInput=RESEARCH_HYBRID;
input ResearchVariant ResearchVariantInput=RESEARCH_BASELINE;
input bool UseArimaFilter=true;
input int ArimaWindow=1000;

CTrade trade;
CArma11SignalFilter arima_filter;
int ema_handle=INVALID_HANDLE;
int adx_handle=INVALID_HANDLE;
int macd_handle=INVALID_HANDLE;
int bands_handle=INVALID_HANDLE;
int rsi_handle=INVALID_HANDLE;
int atr_handle=INVALID_HANDLE;
int h4_ema_handle=INVALID_HANDLE;
datetime last_bar=0;
long signal_count=0;
long order_count=0;
long reject_count=0;
long range_exit_count=0;
long trend_signal_count=0;
long trend_order_count=0;
long trend_reject_count=0;
long range_signal_count=0;
long range_order_count=0;
long range_reject_count=0;
long arima_signal_count=0;
long arima_reject_count=0;
long arima_fit_failure_count=0;
double initial_balance=0.0;

struct BranchTrade
{
   ulong position_id;
   int branch;
   datetime close_time;
   double profit;
};

BranchTrade branch_trades[];

int FindBranchTrade(ulong position_id)
{
   for(int i=0;i<ArraySize(branch_trades);i++)
      if(branch_trades[i].position_id==position_id) return i;
   return -1;
}

void RecordBranchResult(MarketRegime regime,bool accepted)
{
   if(accepted)
   {
      order_count++;
      if(regime==REGIME_TREND) trend_order_count++;
      else if(regime==REGIME_RANGE) range_order_count++;
   }
   else
   {
      reject_count++;
      if(regime==REGIME_TREND) trend_reject_count++;
      else if(regime==REGIME_RANGE) range_reject_count++;
   }
}

void ReportBranchTradeStats()
{
   if(!HistorySelect(0,TimeCurrent()))
   {
      PrintFormat("MACD_BRANCH_HISTORY unavailable error=%d",GetLastError());
      return;
   }

   ArrayResize(branch_trades,0);
   int deals=HistoryDealsTotal();
   for(int i=0;i<deals;i++)
   {
      ulong deal=HistoryDealGetTicket(i);
      if(deal==0 || HistoryDealGetString(deal,DEAL_SYMBOL)!=_Symbol) continue;
      if((ulong)HistoryDealGetInteger(deal,DEAL_MAGIC)!=MagicNumber ||
         (ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal,DEAL_ENTRY)!=DEAL_ENTRY_IN) continue;

      string comment=HistoryDealGetString(deal,DEAL_COMMENT);
      int branch=(StringFind(comment,"MACD_TREND")>=0 ? 1 :
                  (StringFind(comment,"MACD_RANGE")>=0 ? 2 : 0));
      if(branch==0) continue;

      ulong position_id=(ulong)HistoryDealGetInteger(deal,DEAL_POSITION_ID);
      if(FindBranchTrade(position_id)>=0) continue;
      int index=ArraySize(branch_trades);
      if(ArrayResize(branch_trades,index+1)!=index+1) continue;
      branch_trades[index].position_id=position_id;
      branch_trades[index].branch=branch;
      branch_trades[index].close_time=0;
      branch_trades[index].profit=0.0;
   }

   for(int i=0;i<deals;i++)
   {
      ulong deal=HistoryDealGetTicket(i);
      if(deal==0 || HistoryDealGetString(deal,DEAL_SYMBOL)!=_Symbol) continue;
      ENUM_DEAL_ENTRY entry=(ENUM_DEAL_ENTRY)HistoryDealGetInteger(deal,DEAL_ENTRY);
      if(entry!=DEAL_ENTRY_OUT && entry!=DEAL_ENTRY_OUT_BY && entry!=DEAL_ENTRY_INOUT) continue;

      ulong position_id=(ulong)HistoryDealGetInteger(deal,DEAL_POSITION_ID);
      int index=FindBranchTrade(position_id);
      if(index<0) continue;
      branch_trades[index].profit+=HistoryDealGetDouble(deal,DEAL_PROFIT);
      branch_trades[index].close_time=(datetime)HistoryDealGetInteger(deal,DEAL_TIME);
   }

   // Sort completed positions by their final close time for a reproducible branch equity curve.
   for(int i=0;i<ArraySize(branch_trades);i++)
      for(int j=i+1;j<ArraySize(branch_trades);j++)
         if(branch_trades[j].close_time<branch_trades[i].close_time)
         {
            BranchTrade temp=branch_trades[i];
            branch_trades[i]=branch_trades[j];
            branch_trades[j]=temp;
         }

   long trades[3]={0,0,0},wins[3]={0,0,0},losses[3]={0,0,0};
   double pnl[3]={0.0,0.0,0.0},gross_profit[3]={0.0,0.0,0.0};
   double gross_loss[3]={0.0,0.0,0.0},equity[3]={0.0,0.0,0.0};
   double peak[3]={0.0,0.0,0.0},max_dd[3]={0.0,0.0,0.0},max_dd_pct[3]={0.0,0.0,0.0};
   equity[1]=initial_balance; equity[2]=initial_balance;
   peak[1]=initial_balance; peak[2]=initial_balance;

   for(int i=0;i<ArraySize(branch_trades);i++)
   {
      BranchTrade item=branch_trades[i];
      if(item.close_time==0 || item.branch<1 || item.branch>2) continue;
      int branch=item.branch;
      trades[branch]++;
      pnl[branch]+=item.profit;
      equity[branch]+=item.profit;
      if(item.profit>0.0) { wins[branch]++; gross_profit[branch]+=item.profit; }
      else if(item.profit<0.0) { losses[branch]++; gross_loss[branch]+=item.profit; }
      if(equity[branch]>peak[branch]) peak[branch]=equity[branch];
      double drawdown=peak[branch]-equity[branch];
      if(drawdown>max_dd[branch]) max_dd[branch]=drawdown;
      if(peak[branch]>0.0)
      {
         double drawdown_pct=100.0*drawdown/peak[branch];
         if(drawdown_pct>max_dd_pct[branch]) max_dd_pct[branch]=drawdown_pct;
      }
   }

   for(int branch=1;branch<=2;branch++)
   {
      string name=(branch==1 ? "trend" : "range");
      string pf=(gross_loss[branch]<0.0 ?
                 DoubleToString(gross_profit[branch]/MathAbs(gross_loss[branch]),4) :
                 (gross_profit[branch]>0.0 ? "INF" : "0"));
      PrintFormat("MACD_BRANCH name=%s completed=%I64d wins=%I64d losses=%I64d realized_profit=%.2f profit_factor=%s closed_pnl_dd_usd=%.2f closed_pnl_dd_pct=%.4f",
                  name,trades[branch],wins[branch],losses[branch],pnl[branch],pf,
                  max_dd[branch],max_dd_pct[branch]);
   }
}

int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER))
   {
      Print("HybridMACDResearch is restricted to Strategy Tester.");
      return INIT_FAILED;
   }

   if(!ValidParameters(EmaPeriod,AdxPeriod,MacdFast,MacdSlow,MacdSignal,
                       BandsPeriod,BandsDeviation,RsiPeriod,RsiLow,RsiHigh,
                       AtrPeriod,TrendADXMin,RangeADXMax,RiskPercent,StopATR,
                       CommissionPerLot) || TrendTargetR<=0.0 || MagicNumber==0 ||
      !ValidResearchSettings((int)ResearchModeInput,(int)ResearchVariantInput) ||
      ArimaWindow<1000)
      return INIT_PARAMETERS_INCORRECT;

   ema_handle=iMA(_Symbol,_Period,EmaPeriod,0,MODE_EMA,PRICE_CLOSE);
   adx_handle=iADX(_Symbol,_Period,AdxPeriod);
   macd_handle=iMACD(_Symbol,_Period,MacdFast,MacdSlow,MacdSignal,PRICE_CLOSE);
   bands_handle=iBands(_Symbol,_Period,BandsPeriod,0,BandsDeviation,PRICE_CLOSE);
   rsi_handle=iRSI(_Symbol,_Period,RsiPeriod,PRICE_CLOSE);
   atr_handle=iATR(_Symbol,_Period,AtrPeriod);
   if(ResearchVariantInput==RESEARCH_TREND_H4_CONFIRM)
      h4_ema_handle=iMA(_Symbol,PERIOD_H4,EmaPeriod,0,MODE_EMA,PRICE_CLOSE);

   if(ema_handle==INVALID_HANDLE || adx_handle==INVALID_HANDLE ||
      macd_handle==INVALID_HANDLE || bands_handle==INVALID_HANDLE ||
      rsi_handle==INVALID_HANDLE || atr_handle==INVALID_HANDLE ||
      (ResearchVariantInput==RESEARCH_TREND_H4_CONFIRM && h4_ema_handle==INVALID_HANDLE))
   {
      PrintFormat("Indicator initialization failed: %d",GetLastError());
      return INIT_FAILED;
   }

   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetTypeFillingBySymbol(_Symbol);
   initial_balance=AccountInfoDouble(ACCOUNT_BALANCE);
   PrintFormat("MACD_STUDY_INIT mode=%d variant=%d arima=%d window=%d symbol=%s timeframe=%s",
               (int)ResearchModeInput,(int)ResearchVariantInput,
               (UseArimaFilter ? 1 : 0),ArimaWindow,_Symbol,EnumToString(_Period));
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   PrintFormat("MACD_STUDY signals=%I64d orders=%I64d rejected=%I64d range_exits=%I64d",
               signal_count,order_count,reject_count,range_exit_count);
   PrintFormat("MACD_BRANCH_ENTRIES mode=%d variant=%d trend_signals=%I64d trend_orders=%I64d trend_rejected=%I64d range_signals=%I64d range_orders=%I64d range_rejected=%I64d range_exits=%I64d",
               (int)ResearchModeInput,(int)ResearchVariantInput,trend_signal_count,
               trend_order_count,trend_reject_count,range_signal_count,range_order_count,
               range_reject_count,range_exit_count);
   PrintFormat("ARIMA_SUMMARY enabled=%d signals=%I64d rejected=%I64d fit_failures=%I64d",
               (UseArimaFilter ? 1 : 0),arima_signal_count,arima_reject_count,
               arima_fit_failure_count);
   ReportBranchTradeStats();
   if(ema_handle!=INVALID_HANDLE) IndicatorRelease(ema_handle);
   if(adx_handle!=INVALID_HANDLE) IndicatorRelease(adx_handle);
   if(macd_handle!=INVALID_HANDLE) IndicatorRelease(macd_handle);
   if(bands_handle!=INVALID_HANDLE) IndicatorRelease(bands_handle);
   if(rsi_handle!=INVALID_HANDLE) IndicatorRelease(rsi_handle);
   if(atr_handle!=INVALID_HANDLE) IndicatorRelease(atr_handle);
   if(h4_ema_handle!=INVALID_HANDLE) IndicatorRelease(h4_ema_handle);
}

bool ReadValue(int handle,int buffer,int shift,double &value)
{
   double data[1];
   if(CopyBuffer(handle,buffer,shift,1,data)!=1 ||
      data[0]==EMPTY_VALUE || !MathIsValidNumber(data[0])) return false;
   value=data[0];
   return true;
}

bool ReadSymbolPositions(bool &has_symbol_position,ulong &own_ticket,
                         int &own_type,string &own_comment)
{
   has_symbol_position=false;
   own_ticket=0;
   own_type=-1;
   own_comment="";

   for(int i=PositionsTotal()-1;i>=0;i--)
   {
      ulong ticket=PositionGetTicket(i);
      if(ticket==0) continue;
      if(PositionGetString(POSITION_SYMBOL)!=_Symbol) continue;

      has_symbol_position=true;
      if((ulong)PositionGetInteger(POSITION_MAGIC)==MagicNumber)
      {
         own_ticket=ticket;
         own_type=(int)PositionGetInteger(POSITION_TYPE);
         own_comment=PositionGetString(POSITION_COMMENT);
      }
   }
   return true;
}

bool ReadSignals(double &adx,double &plus_di,double &minus_di,
                 double &ema,double &macd1,double &signal1,
                 double &macd2,double &signal2,double &upper1,
                 double &lower1,double &middle1,double &middle2,double &upper2,
                 double &lower2,double &rsi2,double &atr)
{
   return ReadValue(adx_handle,0,1,adx) &&
          ReadValue(adx_handle,1,1,plus_di) &&
          ReadValue(adx_handle,2,1,minus_di) &&
          ReadValue(ema_handle,0,1,ema) &&
          ReadValue(macd_handle,0,1,macd1) &&
          ReadValue(macd_handle,1,1,signal1) &&
          ReadValue(macd_handle,0,2,macd2) &&
          ReadValue(macd_handle,1,2,signal2) &&
          ReadValue(bands_handle,0,1,middle1) &&
          ReadValue(bands_handle,0,2,middle2) &&
          ReadValue(bands_handle,1,1,upper1) &&
          ReadValue(bands_handle,2,1,lower1) &&
          ReadValue(bands_handle,1,2,upper2) &&
          ReadValue(bands_handle,2,2,lower2) &&
          ReadValue(rsi_handle,0,2,rsi2) &&
          ReadValue(atr_handle,0,1,atr);
}

bool ResultAccepted(bool sent)
{
   uint code=trade.ResultRetcode();
   return sent && (code==TRADE_RETCODE_DONE || code==TRADE_RETCODE_PLACED);
}

bool ReadArimaForecast(double &forecast,datetime &training_time,bool &refitted)
{
   forecast=0.0;
   refitted=false;
   training_time=iTime(_Symbol,_Period,1);
   if(training_time<=0 || ArimaWindow<1000) return false;

   double closes[];
   ArraySetAsSeries(closes,false);
   int required=ArimaWindow+1;
   int copied=CopyClose(_Symbol,_Period,1,required,closes);
   if(copied!=required) return false;

   double returns[];
   if(ArrayResize(returns,ArimaWindow)!=ArimaWindow) return false;
   for(int i=0;i<ArimaWindow;i++)
   {
      if(closes[i]<=0.0 || closes[i+1]<=0.0) return false;
      returns[i]=MathLog(closes[i+1]/closes[i]);
      if(!MathIsValidNumber(returns[i])) return false;
   }
   return arima_filter.Update(training_time,returns,ArimaWindow,forecast,refitted);
}

void OnTick()
{
   datetime current_bar=iTime(_Symbol,_Period,0);
   if(current_bar==0 || current_bar==last_bar) return;
   last_bar=current_bar;

   double arima_forecast=0.0;
   datetime arima_training_time=0;
   bool arima_refitted=false;
   bool arima_available=true;
   if(UseArimaFilter)
   {
      arima_available=ReadArimaForecast(arima_forecast,arima_training_time,arima_refitted);
      if(arima_refitted)
      {
         if(!arima_available) arima_fit_failure_count++;
         PrintFormat("ARIMA_FIT time=%s training_last=%s n=%d valid=%d phi=%.8f theta=%.8f",
                     TimeToString(current_bar,TIME_DATE|TIME_MINUTES),
                     TimeToString(arima_training_time,TIME_DATE|TIME_MINUTES),
                     ArimaWindow,(arima_available ? 1 : 0),arima_filter.Phi(),
                     arima_filter.Theta());
      }
      if(arima_available)
         PrintFormat("ARIMA_FORECAST time=%s training_last=%s n=%d phi=%.8f theta=%.8f value=%.12g",
                     TimeToString(current_bar,TIME_DATE|TIME_MINUTES),
                     TimeToString(arima_training_time,TIME_DATE|TIME_MINUTES),
                     arima_filter.Observations(),arima_filter.Phi(),
                     arima_filter.Theta(),arima_forecast);
   }

   if(Bars(_Symbol,_Period)<EmaPeriod+2) return;

   double adx,plus_di,minus_di,ema,macd1,signal1,macd2,signal2;
   double upper1,lower1,middle1,middle2,upper2,lower2,rsi2,atr;
   if(!ReadSignals(adx,plus_di,minus_di,ema,macd1,signal1,macd2,signal2,
                   upper1,lower1,middle1,middle2,upper2,lower2,rsi2,atr) || atr<=0.0)
      return;

   double close1=iClose(_Symbol,_Period,1);
   double close2=iClose(_Symbol,_Period,2);
   if(close1<=0.0 || close2<=0.0) return;

   bool has_symbol_position;
   ulong own_ticket;
   int own_type;
   string own_comment;
   if(!ReadSymbolPositions(has_symbol_position,own_ticket,own_type,own_comment)) return;

   if(own_ticket!=0 && StringFind(own_comment,"MACD_RANGE")>=0)
   {
      int side=(own_type==POSITION_TYPE_BUY ? 1 : -1);
      if(RangeMeanExit(side,close1,middle1))
      {
         bool closed=trade.PositionClose(own_ticket);
         if(ResultAccepted(closed)) range_exit_count++;
         else PrintFormat("Range exit failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription());
      }
      return;
   }

   // Any position on this symbol blocks entry. Foreign positions are never managed.
   if(has_symbol_position) return;

   MarketRegime regime=ClassifyRegime(adx,TrendADXMin,RangeADXMax);
   int direction=0;
   if(ResearchModeAllows((int)ResearchModeInput,regime))
   {
      if(regime==REGIME_TREND)
      {
         if(ResearchVariantInput==RESEARCH_TREND_MOMENTUM)
            direction=TrendMomentumSignal(close1,ema,adx,plus_di,minus_di,
                                           macd1,signal1,macd2,signal2,TrendADXMin);
         else if(ResearchVariantInput==RESEARCH_TREND_H4_CONFIRM)
         {
            direction=TrendSignal(close1,ema,adx,plus_di,minus_di,
                                  macd1,signal1,macd2,signal2,TrendADXMin);
            if(direction!=0)
            {
               double h4_close1=iClose(_Symbol,PERIOD_H4,1);
               double h4_ema1,h4_ema2;
               if(h4_close1<=0.0 || !MathIsValidNumber(h4_close1) ||
                  !ReadValue(h4_ema_handle,0,1,h4_ema1) ||
                  !ReadValue(h4_ema_handle,0,2,h4_ema2) ||
                  !HigherTimeframeTrendAllows(direction,h4_close1,h4_ema1,h4_ema2))
                  direction=0;
            }
         }
         else if(ResearchVariantInput==RESEARCH_TREND_PULLBACK)
            direction=TrendPullbackSignal(close1,close2,ema,middle1,middle2,
                                           adx,plus_di,minus_di,macd1,signal1,
                                           TrendADXMin);
         else
            direction=TrendSignal(close1,ema,adx,plus_di,minus_di,
                                  macd1,signal1,macd2,signal2,TrendADXMin);
      }
      else if(regime==REGIME_RANGE)
      {
         if(ResearchVariantInput==RESEARCH_RANGE_NO_MACD)
            direction=RangeSignalNoMacd(adx,close2,lower2,upper2,rsi2,close1,
                                        lower1,upper1,RangeADXMax,RsiLow,RsiHigh);
         else
            direction=RangeSignal(adx,close2,lower2,upper2,rsi2,close1,
                                  lower1,upper1,macd1,signal1,macd2,signal2,
                                  RangeADXMax,RsiLow,RsiHigh);
      }
   }
   if(direction==0) return;
   signal_count++;
   if(regime==REGIME_TREND) trend_signal_count++;
   else if(regime==REGIME_RANGE) range_signal_count++;

   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.ask<=0.0 || tick.bid<=0.0)
   {
      RecordBranchResult(regime,false);
      return;
   }

   if(UseArimaFilter)
   {
      arima_signal_count++;
      double midpoint=(tick.ask+tick.bid)*0.5;
      double estimated_cost=(tick.ask-tick.bid+CommissionPerLot/100000.0)/midpoint;
      bool allowed=arima_available && direction*arima_forecast>estimated_cost;
      PrintFormat("ARIMA_DECISION time=%s direction=%d available=%d forecast=%.12g cost=%.12g allowed=%d",
                  TimeToString(current_bar,TIME_DATE|TIME_MINUTES),direction,
                  (arima_available ? 1 : 0),arima_forecast,estimated_cost,
                  (allowed ? 1 : 0));
      if(!allowed)
      {
         arima_reject_count++;
         RecordBranchResult(regime,false);
         return;
      }
   }

   double tick_size=SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE);
   double volume_step=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP);
   double volume_min=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN);
   double volume_max=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   if(tick_size<=0.0 || volume_step<=0.0 || volume_min<=0.0 || volume_max<volume_min)
   {
      RecordBranchResult(regime,false);
      return;
   }

   double price=(direction>0 ? tick.ask : tick.bid);
   double stop_distance=StopATR*atr;
   double stop=(direction>0 ? MathFloor((price-stop_distance)/tick_size)*tick_size
                            : MathCeil((price+stop_distance)/tick_size)*tick_size);
   double actual_distance=MathAbs(price-stop);
   double target=(direction>0 ? MathCeil((price+TrendTargetR*actual_distance)/tick_size)*tick_size
                              : MathFloor((price-TrendTargetR*actual_distance)/tick_size)*tick_size);
   stop=NormalizeDouble(stop,_Digits);
   target=NormalizeDouble(target,_Digits);

   double minimum_distance=(double)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL)*_Point;
   if(actual_distance<=0.0 || stop<=0.0 || target<=0.0 ||
      (direction>0 && (tick.bid-stop<minimum_distance || target-tick.ask<minimum_distance)) ||
      (direction<0 && (stop-tick.ask<minimum_distance || tick.bid-target<minimum_distance)))
   {
      RecordBranchResult(regime,false);
      return;
   }

   double loss_per_lot=0.0;
   ENUM_ORDER_TYPE order_type=(direction>0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL);
   if(!OrderCalcProfit(order_type,_Symbol,1.0,price,stop,loss_per_lot) || loss_per_lot>=0.0)
   {
      RecordBranchResult(regime,false);
      return;
   }

   double risk_budget=AccountInfoDouble(ACCOUNT_EQUITY)*RiskPercent/100.0;
   double volume=VolumeFromRisk(risk_budget,-loss_per_lot,CommissionPerLot,
                                volume_min,volume_max,volume_step);
   if(volume<=0.0)
   {
      RecordBranchResult(regime,false);
      return;
   }
   volume=NormalizeDouble(volume,8);

   bool trend_trade=(regime==REGIME_TREND);
   double take_profit=(trend_trade ? target : 0.0);
   string comment=(trend_trade ? "MACD_TREND" : "MACD_RANGE");
   bool sent=(direction>0 ? trade.Buy(volume,_Symbol,0.0,stop,take_profit,comment)
                          : trade.Sell(volume,_Symbol,0.0,stop,take_profit,comment));
   if(ResultAccepted(sent)) RecordBranchResult(regime,true);
   else
   {
      RecordBranchResult(regime,false);
      PrintFormat("Entry failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription());
   }
}
