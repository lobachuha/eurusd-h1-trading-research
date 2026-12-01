#ifndef HYBRID_ARIMA_FILTER_MQH
#define HYBRID_ARIMA_FILTER_MQH

class CArma11SignalFilter
{
private:
   double m_mean;
   double m_scale;
   double m_phi;
   double m_theta;
   double m_last_y;
   double m_last_error;
   datetime m_week_key;
   datetime m_last_time;
   bool m_valid;
   int m_observations;

   double ResidualSum(const double &values[],int count,double phi,double theta)
   {
      double previous_error=0.0;
      double total=0.0;
      for(int i=0;i<count;i++)
      {
         double previous_value=(i>0 ? values[i-1] : 0.0);
         double error=values[i]-phi*previous_value-theta*previous_error;
         total+=error*error;
         previous_error=error;
      }
      return total;
   }

   datetime WeekKey(datetime value)
   {
      MqlDateTime parts;
      if(!TimeToStruct(value,parts)) return 0;
      int seconds_of_day=parts.hour*3600+parts.min*60+parts.sec;
      int days_from_monday=(parts.day_of_week+6)%7;
      return value-seconds_of_day-days_from_monday*86400;
   }

   bool Fit(const double &raw[],int count)
   {
      if(count<24) return false;
      double mean=0.0;
      for(int i=0;i<count;i++)
      {
         if(!MathIsValidNumber(raw[i])) return false;
         mean+=raw[i];
      }
      mean/=count;
      double variance=0.0;
      for(int i=0;i<count;i++)
      {
         double centered=raw[i]-mean;
         variance+=centered*centered;
      }
      double scale=MathSqrt(variance/count);
      if(!MathIsValidNumber(scale) || scale<1e-14) return false;

      double values[];
      if(ArrayResize(values,count)!=count) return false;
      for(int i=0;i<count;i++) values[i]=(raw[i]-mean)/scale;

      double best_phi=0.0,best_theta=0.0;
      double best_score=ResidualSum(values,count,0.0,0.0);
      double initial_phi[4]={0.0,0.5,-0.5,0.25};
      double initial_theta[4]={0.0,0.25,0.25,-0.5};
      for(int start=0;start<4;start++)
      {
         double phi=initial_phi[start],theta=initial_theta[start];
         double score=ResidualSum(values,count,phi,theta);
         double step=0.25;
         while(step>=0.0002)
         {
            bool improved=true;
            while(improved)
            {
               improved=false;
               for(int move=0;move<8;move++)
               {
                  double dphi=0.0,dtheta=0.0;
                  if(move==0) dphi=step;
                  else if(move==1) dphi=-step;
                  else if(move==2) dtheta=step;
                  else if(move==3) dtheta=-step;
                  else if(move==4) { dphi=step; dtheta=step; }
                  else if(move==5) { dphi=step; dtheta=-step; }
                  else if(move==6) { dphi=-step; dtheta=step; }
                  else { dphi=-step; dtheta=-step; }

                  double candidate_phi=MathMax(-0.98,MathMin(0.98,phi+dphi));
                  double candidate_theta=MathMax(-0.98,MathMin(0.98,theta+dtheta));
                  double candidate_score=ResidualSum(values,count,candidate_phi,candidate_theta);
                  if(candidate_score+1e-12<score)
                  {
                     phi=candidate_phi;
                     theta=candidate_theta;
                     score=candidate_score;
                     improved=true;
                  }
               }
            }
            step*=0.5;
         }
         if(score<best_score)
         {
            best_phi=phi;
            best_theta=theta;
            best_score=score;
         }
      }

      double previous_error=0.0;
      for(int i=0;i<count;i++)
      {
         double previous_value=(i>0 ? values[i-1] : 0.0);
         previous_error=values[i]-best_phi*previous_value-best_theta*previous_error;
      }
      if(!MathIsValidNumber(best_score) || best_score>=count*4.0 ||
         MathAbs(best_phi)>=0.979 || MathAbs(best_theta)>=0.979)
         return false;

      m_mean=mean;
      m_scale=scale;
      m_phi=best_phi;
      m_theta=best_theta;
      m_last_y=values[count-1];
      m_last_error=previous_error;
      m_observations=count;
      return true;
   }

   bool RefreshState(const double &raw[],int count)
   {
      if(!m_valid || count<1 || m_scale<=0.0) return false;
      double previous_error=0.0;
      double last_y=0.0;
      for(int i=0;i<count;i++)
      {
         double normalized=(raw[i]-m_mean)/m_scale;
         if(!MathIsValidNumber(normalized)) return false;
         double previous_value=(i>0 ? (raw[i-1]-m_mean)/m_scale : 0.0);
         previous_error=normalized-m_phi*previous_value-m_theta*previous_error;
         last_y=normalized;
      }
      if(!MathIsValidNumber(previous_error)) return false;
      m_last_y=last_y;
      m_last_error=previous_error;
      return true;
   }

public:
   CArma11SignalFilter()
   {
      Reset();
   }

   void Reset()
   {
      m_mean=0.0;
      m_scale=0.0;
      m_phi=0.0;
      m_theta=0.0;
      m_last_y=0.0;
      m_last_error=0.0;
      m_week_key=0;
      m_last_time=0;
      m_valid=false;
      m_observations=0;
   }

   bool Update(datetime training_bar_time,const double &returns[],int count,
               double &forecast,bool &refitted)
   {
      forecast=0.0;
      refitted=false;
      if(count<24 || training_bar_time<=0) return false;
      datetime week=WeekKey(training_bar_time);
      if(week==0) return false;

      if(week!=m_week_key)
      {
         m_week_key=week;
         refitted=true;
         m_valid=Fit(returns,count);
         if(!m_valid)
         {
            m_phi=0.0;
            m_theta=0.0;
            m_observations=0;
         }
         m_last_time=training_bar_time;
      }
      else if(training_bar_time!=m_last_time)
      {
         if(m_valid && !RefreshState(returns,count)) m_valid=false;
         m_last_time=training_bar_time;
      }

      if(!m_valid) return false;
      double normalized_forecast=m_phi*m_last_y+m_theta*m_last_error;
      forecast=m_mean+m_scale*normalized_forecast;
      return MathIsValidNumber(forecast);
   }

   bool IsValid() const { return m_valid; }
   double Phi() const { return m_phi; }
   double Theta() const { return m_theta; }
   int Observations() const { return m_observations; }
   datetime WeekStart() const { return m_week_key; }
};

#endif
