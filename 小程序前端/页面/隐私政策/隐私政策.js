// 【模块职责】职责：隐私说明正文页，给登录页和设置页提供统一的隐私告知与联系邮箱。
// 上游：登录页“隐私说明”链接、设置页“隐私政策”。
// 下游：纯静态文案，只有复制邮箱的本地操作，不调接口。
Page({
  data: {
    updatedAt: '2026-11-27',
    contactEmail: '136948924@qq.com'
  },

  // 一键复制隐私联系邮箱，方便用户反馈数据相关问题。
  copyContact() {
    wx.setClipboardData({
      data: this.data.contactEmail,
      success: () => wx.showToast({ title: '邮箱已复制', icon: 'none' })
    });
  }
});
