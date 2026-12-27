import type { ThemeConfig } from 'antd'

// 澜序的共用主题
export const theme: ThemeConfig = {
  token: {
    colorPrimary: '#11665F',
    colorInfo: '#11665F',
    colorSuccess: '#197553',
    colorError: '#FF5D34',
    colorTextBase: '#152D3B',
    colorBgLayout: '#F6F8F9',
    borderRadius: 8,
    fontSize: 14,
    fontSizeLG: 16,
    fontSizeSM: 12,
    lineHeight: 1.5715,
    controlHeight: 38,
    fontFamily:
      "'PingFang SC', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Microsoft YaHei', sans-serif",
    boxShadowSecondary:
      '0px 4px 6px -2px rgba(16, 24, 40, 0.03), 0px 12px 16px -4px rgba(16, 24, 40, 0.08)',
  },
  components: {
    Layout: {
      siderBg: '#f2f7f9',
      headerBg: '#ffffff',
      headerHeight: 58,
      bodyBg: '#F6F8F9',
    },
    Menu: {
      itemBg: 'transparent',
      itemSelectedBg: '#d9f2eb',
      itemSelectedColor: '#11665F',
      itemHoverBg: '#eaf3f4',
      itemColor: '#344e5e',
      itemHeight: 44,
      itemMarginInline: 10,
      itemMarginBlock: 4,
      fontSize: 14,
      groupTitleColor: '#536575',
      groupTitleFontSize: 12,
    },
    Card: {
      borderRadiusLG: 12,
    },
    Button: {
      controlHeight: 38,
      fontWeight: 500,
    },
    Input: {
      fontSize: 14,
    },
    Modal: {
      borderRadiusLG: 16,
      titleFontSize: 17,
      headerBg: '#ffffff',
      paddingMD: 24,
      paddingContentHorizontalLG: 24,
    },
  },
}
