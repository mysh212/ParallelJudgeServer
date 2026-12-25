<template>
  <div class="echarts"></div>
</template>

<script>
  import * as echarts from 'echarts/lib/echarts'

  // the look of ECharts 3, the charts of the pages were made for it
  const axis = {
    axisLine: {lineStyle: {color: '#333'}},
    axisTick: {show: true, lineStyle: {color: '#333'}},
    axisLabel: {color: '#333'}
  }
  const theme = {
    color: ['#c23531', '#2f4554', '#61a0a8', '#d48265', '#91c7ae', '#749f83', '#ca8622', '#bda29a', '#6e7074', '#546570', '#c4ccd3'],
    title: {top: 0, textStyle: {color: '#333'}},
    legend: {top: 0, bottom: 'auto', textStyle: {color: '#333'}},
    toolbox: {top: 0, iconStyle: {borderColor: '#666'}},
    grid: {top: 60, bottom: 60, outerBoundsMode: 'none'},
    categoryAxis: axis,
    timeAxis: axis,
    valueAxis: {...axis, axisLine: {show: true, lineStyle: {color: '#333'}}, splitLine: {lineStyle: {color: '#ccc'}}},
    // names must not be cut off
    pie: {label: {overflow: 'none'}, labelLine: {length2: 5}}
  }

  export default {
    name: 'ECharts',
    props: {
      options: Object,
      initOptions: Object,
      autoResize: Boolean
    },
    mounted () {
      // not in data, Vue must not observe the chart
      this.chart = echarts.init(this.$el, theme, this.initOptions)
      this.chart.setOption(this.options)
      if (this.autoResize) {
        window.addEventListener('resize', this.resize)
      }
    },
    beforeDestroy () {
      window.removeEventListener('resize', this.resize)
      this.chart.dispose()
    },
    methods: {
      resize () {
        this.chart.resize()
      },
      showLoading (options) {
        this.chart.showLoading('default', options)
      },
      hideLoading () {
        this.chart.hideLoading()
      }
    },
    watch: {
      options: {
        deep: true,
        handler (options, old) {
          this.chart.setOption(options, options !== old)
        }
      }
    }
  }
</script>

<style>
  .echarts {
    width: 600px;
    height: 400px;
  }
</style>
