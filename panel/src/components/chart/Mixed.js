import Chart from 'react-apexcharts';
import { tokens } from 'theme/tokens';

// Download = brand purple, Upload = its light tint (same family, separated by lightness),
// Count = amber line. Series also differ by legend label and the count line's width.
const SERIES_COLORS = [tokens.primary, tokens.primarySoft, tokens.warning];

const Mixed = ({
  data,
  height,
  type,
  max,
  width,
  count = false,
  isLoading = true,
  error = false
}) => {
  const state = {
    series: data.data,
    options: {
      colors: SERIES_COLORS,
      chart: {
        zoom: {
          enabled: false
        },
        toolbar: {
          show: false
        },
        height: 350,
        type: 'line',
        stacked: false
      },
      noData: {
        text: isLoading
          ? 'Loading...'
          : error
            ? 'Traffic report failed to load'
            : 'No traffic in this range',
        align: 'center',
        verticalAlign: 'middle',
        offsetX: 0,
        offsetY: 0,
        style: {
          color: tokens.inkMuted,
          fontSize: '14px',
          fontFamily: 'Helvetica'
        }
      },
      toolbar: {
        show: false
      },
      dataLabels: {
        enabled: false
      },
      stroke: {
        width: [1, 1, 4]
      },
      xaxis: {
        categories: data.labels
      },
      yaxis: [
        {
          max: max + 0.5,
          min: 0,
          axisTicks: {
            show: true
          },
          axisBorder: {
            show: true,
            color: tokens.inkMuted
          },
          labels: {
            style: {
              colors: tokens.inkMuted
            }
          },
          title: {
            text: 'Download / Upload',
            style: {
              color: tokens.inkMuted
            }
          },
          tooltip: {
            enabled: true
          }
        },
        {
          max: max + 0.5,
          min: 0,
          seriesName: 'Income',
          opposite: true,
          axisTicks: {
            show: false
          },
          axisBorder: {
            show: false
          },
          labels: {
            show: false
          }
        },
        ...(count
          ? [
              {
                seriesName: 'Revenue',
                opposite: true,
                axisTicks: {
                  show: true
                },
                axisBorder: {
                  show: true,
                  color: tokens.warning
                },
                labels: {
                  style: {
                    colors: tokens.warning
                  }
                },
                title: {
                  text: 'Count',
                  style: {
                    color: tokens.warning
                  }
                }
              }
            ]
          : [])
      ],
      tooltip: {
        fixed: {
          enabled: true,
          position: 'topLeft', // topRight, topLeft, bottomRight, bottomLeft
          offsetY: 30,
          offsetX: 60
        }
      },
      legend: {
        horizontalAlign: 'left'
      }
    }
  };

  return (
    <div id="chart">
      <Chart
        options={state.options}
        series={state.series}
        type="line"
        height={height}
        width={width}
      />
    </div>
  );
};
export default Mixed;
