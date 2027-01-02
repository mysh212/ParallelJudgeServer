<template>
  <div class="panel" :class="{'small': small}">
    <header>
      <div class="title">
        <template v-if="$slots.title">
          <slot name="title"></slot>
        </template>
        <template v-else>
          {{title}}
        </template>
      </div>

      <div v-if="$slots.header" class="header_right">
        <slot name="header"></slot>
      </div>
    </header>

    <div class="body">
      <slot></slot>
    </div>
  </div>
</template>

<script>
  export default {
    name: 'Panel',
    props: {
      title: {
        type: String,
        required: false
      },
      small: {
        type: Boolean,
        default: false
      }
    }
  }
</script>
<style scoped lang="less">
  .panel {
    margin-bottom: 20px;
    background-color: var(--adm-surface, #fff);
    border: 1px solid var(--adm-border, #e8ecf1);
    border-radius: var(--adm-radius-lg, 14px);
    box-shadow: var(--adm-shadow-xs, 0 1px 2px rgba(16, 24, 40, .04));
    overflow: hidden;

    &.small {
      max-width: 830px;
      min-width: 700px;
      margin-left: 20px;
      margin-top: 10px;
    }

    header {
      position: relative;
      z-index: 10;
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px 16px;
      padding: 16px 22px;
      border-bottom: 1px solid #f1f3f7;

      > .title {
        margin: 0;
        color: var(--adm-text, #1f2733);
        font-size: 15.5px;
        font-weight: 700;
        letter-spacing: -.005em;
        line-height: 1.4;
        min-width: 0;
        flex: 0 1 auto;
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
      }

      > .header_right {
        margin-left: auto;
        flex: 1 1 300px;
        min-width: 0;
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: 10px;
        flex-wrap: wrap;
      }
    }

    .body {
      padding: 20px 22px 22px;
    }
  }
</style>
<style lang="less">
  .panel-options {
    background-color: transparent;
    position: relative;
    min-height: 50px;
    button {
      margin-top: 18px;
      margin-right: 10px;
    }
    > .page {
      position: absolute;
      right: 0;
      top: 14px;
    }
  }
</style>
