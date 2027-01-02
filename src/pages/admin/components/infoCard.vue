<template>
  <el-card :body-style="{padding: '18px 20px'}" class="info-card">
    <div class="info-card-inner">
      <div class="info-icon" :style="{background: color + '14', color: color}">
        <i :class="icon" :style="{'font-size': iconSize}"></i>
      </div>
      <div class="info-text">
        <p class="info-value" :style="textStyle">{{value}}</p>
        <p class="info-label">{{message}}</p>
      </div>
    </div>
  </el-card>
</template>

<script>
  export default {
    name: 'inforCard',
    props: {
      value: [String, Number],
      color: String,
      message: String,
      icon: String,
      iconSize: {
        type: String,
        default: '22px'
      },
      countSize: {
        type: String,
        default: '26px'
      },
      countWeight: {
        type: Number,
        default: 700
      }
    },
    computed: {
      textStyle () {
        return {
          'font-size': this.countSize,
          'font-weight': this.countWeight
        }
      }
    }
  }
</script>

<style lang="less" scoped>
  .info-card {
    width: 100%;
    border-radius: var(--adm-radius-lg, 14px);
    border-color: var(--adm-border, #e8ecf1);
    box-shadow: var(--adm-shadow-xs, 0 1px 2px rgba(16, 24, 40, .04));
    transition: transform .18s ease, box-shadow .18s ease;

    &:hover {
      transform: translateY(-2px);
      box-shadow: var(--adm-shadow-sm, 0 4px 14px rgba(16, 24, 40, .08));
    }

    /deep/ .el-card__body {
      height: 100%;
    }
  }

  .info-card-inner {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .info-icon {
    width: 46px;
    height: 46px;
    flex: 0 0 46px;
    border-radius: 13px;
    display: inline-flex;
    align-items: center;
    justify-content: center;

    i {
      line-height: 1;
    }
  }

  .info-text {
    min-width: 0;

    p {
      margin: 0;
    }
  }

  .info-value {
    color: var(--adm-text, #1f2733);
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
  }

  .info-label {
    margin-top: 3px !important;
    font-size: 12.5px;
    color: var(--adm-text-3, #97a1af);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
