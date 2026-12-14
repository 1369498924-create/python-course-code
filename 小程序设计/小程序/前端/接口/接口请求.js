const app = getApp();

// 后端成功返回 JSON；失败时可能是 HTML/纯文本，不能直接 JSON.parse
function 解析返回(raw) {
  if (typeof raw !== 'string') return raw;
  if (!raw) return {};
  try {
    return JSON.parse(raw);
  } catch (e) {
    return { message: raw.slice(0, 200) || '服务器返回了无法解析的内容' };
  }
}

function 取出错误文案(data, fallback) {
  if (!data) return fallback;
  const detail = data.detail;
  if (typeof detail === 'string' && detail) return detail;
  return data.message || data.msg || fallback;
}

// 登录过期统一回登录页；注意只在有 token 时跳，避免登录页本身 401 反复跳
function 处理登录过期() {
  wx.removeStorageSync('token');
  wx.removeStorageSync('userInfo');
  if (app.globalData) app.globalData.token = '';
  const pages = getCurrentPages();
  const current = pages.length ? pages[pages.length - 1].route : '';
  if (current !== '页面/登录/登录') {
    wx.redirectTo({ url: '/页面/登录/登录' });
  }
}

function 等待后端地址() {
  const current = getApp();
  return (current && current.globalData && current.globalData.apiReady) || Promise.resolve();
}

function request(options) {
  return 等待后端地址().then(() => new Promise((resolve, reject) => {
    const current = getApp();
    wx.request({
      url: current.globalData.baseUrl + options.url,
      method: options.method || 'GET',
      data: options.data || {},
      timeout: 60000,
      header: {
        'Content-Type': 'application/json',
        'Authorization': app.globalData.token ? 'Bearer ' + app.globalData.token : ''
      },
      success(res) {
        if (res.statusCode === 401 && !options.skipAuthRedirect) {
          处理登录过期();
          reject({ statusCode: 401, data: res.data, message: '登录已过期，请重新登录' });
          return;
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
          return;
        }
        // 400 / 403 / 404 / 500 不再当成功数据交给页面
        reject({
          statusCode: res.statusCode,
          data: res.data,
          message: 取出错误文案(res.data, '请求失败（' + res.statusCode + '）')
        });
      },
      fail(err) {
        if (!options.silentNetworkToast) wx.showToast({ title: '网络请求失败', icon: 'none' });
        reject(err);
      }
    });
  }));
}

// 上传图片（通用：第二个参数是接口路径，例如 '/meals/recognize'、'/community/upload'）
function uploadFile(path, filePath, formData, fileField) {
  return 等待后端地址().then(() => new Promise((resolve, reject) => {
    const current = getApp();
    wx.uploadFile({
      url: current.globalData.baseUrl + path,
      filePath: filePath,
      name: fileField || 'image',
      formData: formData || {},
      timeout: 180000,
      header: {
        'Authorization': app.globalData.token ? 'Bearer ' + app.globalData.token : ''
      },
      success(res) {
        if (res.statusCode === 401) {
          处理登录过期();
          reject({ statusCode: 401, data: 解析返回(res.data), message: '登录已过期，请重新登录' });
          return;
        }
        const data = 解析返回(res.data);
        if (res.statusCode < 200 || res.statusCode >= 300) {
          reject({
            statusCode: res.statusCode,
            data,
            message: 取出错误文案(data, '上传失败（' + res.statusCode + '）')
          });
          return;
        }
        resolve(data);
      },
      fail(err) {
        wx.showToast({ title: '上传失败', icon: 'none' });
        reject(err);
      }
    });
  }));
}

// 上传图片（用于拍照识别）
function uploadImage(filePath) {
  return uploadFile('/meals/recognize', filePath);
}

// API 接口
module.exports = {
  // 用户
  login: (data) => request({ url: '/auth/login', method: 'POST', data, skipAuthRedirect: true }),
  register: (data) => request({ url: '/auth/register', method: 'POST', data, skipAuthRedirect: true }),
  wechatLogin: (data) => request({ url: '/auth/wechat-login', method: 'POST', data, skipAuthRedirect: true }),
  bindWechat: (code) => request({ url: '/auth/bind-wechat', method: 'POST', data: { code }, skipAuthRedirect: true }),
  getWechatBindings: () => request({ url: '/auth/bindings', skipAuthRedirect: true }),
  getWechatStatus: () => request({ url: '/auth/wechat-status', skipAuthRedirect: true }),
  forgotPassword: (username) => request({ url: '/auth/forgot-password', method: 'POST', data: { username }, skipAuthRedirect: true }),
  resetPassword: (data) => request({ url: '/auth/reset-password', method: 'POST', data, skipAuthRedirect: true }),
  changePassword: (data) => request({ url: '/auth/change-password', method: 'POST', data }),
  deleteAccount: (password) => request({ url: '/auth/account', method: 'DELETE', data: { password } }),

  // 健康档案
  getProfile: () => request({ url: '/profile' }),
  updateProfile: (data) => request({ url: '/profile', method: 'PUT', data }),
  updateNickname: (nickname) => request({
    url: '/profile/nickname',
    method: 'PUT',
    data: { nickname }
  }),
  getHealthOptions: () => request({ url: '/profile/health-options' }),
  getProfileVisitors: (params) => request({ url: '/profile/visitors', data: params || {} }),
  clearProfileVisitors: () => request({ url: '/profile/visitors', method: 'DELETE' }),
  setProfilePrivacy: (incognito) => request({
    url: '/profile/privacy',
    method: 'PUT',
    data: { incognito: !!incognito }
  }),
  getPrivacySettings: () => request({ url: '/profile/settings' }),
  updatePrivacySettings: (data) => request({
    url: '/profile/settings',
    method: 'PUT',
    data: data || {}
  }),
  uploadAvatar: (filePath) => uploadFile('/profile/avatar', filePath),

  // 主页装扮：预设主题与自定义壁纸
  getHomeTheme: () => request({ url: '/profile/theme' }),
  getWarmMessage: () => request({
    url: '/home/warm-message',
    skipAuthRedirect: true,
    silentNetworkToast: true
  }),
  updateHomeTheme: (data) => request({
    url: '/profile/theme',
    method: 'PUT',
    data: data || {}
  }),
  uploadHomeThemeImage: (filePath) => uploadFile('/profile/theme-image', filePath),
  getProfileWallpaper: () => request({ url: '/profile/wallpaper' }),
  updateProfileWallpaper: (imageUrl) => request({
    url: '/profile/wallpaper',
    method: 'PUT',
    data: { imageUrl: imageUrl || '' }
  }),
  clearProfileWallpaper: () => request({ url: '/profile/wallpaper', method: 'DELETE' }),

  // 食堂菜品
  getDishes: (params) => request({ url: '/dishes', data: params }),
  getDishThumbs: (ids) => request({ url: '/dishes/thumbs', method: 'POST', data: { ids } }),
  suggestDishes: (q) => request({ url: '/dishes/suggest', data: { q } }),
  getDishDetail: (id) => request({ url: '/dishes/' + id }),
  getDishMeta: () => request({ url: '/dishes/meta' }),
  submitDish: (data) => request({ url: '/dishes/submissions', method: 'POST', data }),
  getMyDishSubmissions: () => request({ url: '/dishes/submissions/mine' }),

  // 饮食记录
  getMeals: (params) => request({ url: '/meals', data: params }),
  createMeal: (data) => request({ url: '/meals', method: 'POST', data }),
  deleteMeal: (id) => request({ url: '/meals/' + id, method: 'DELETE' }),

  // 统计
  getDailyStats: () => request({ url: '/stats/daily' }),
  getWeeklyStats: () => request({ url: '/stats/weekly' }),

  // 推荐
  getRecommendation: (params) => request({ url: '/recommendation', data: params }),

  // 体型识别（身材拍照估算 / 保存当前与目标身材）
  getShapeOptions: () => request({ url: '/shape/options' }),
  analyzeShape: (filePath) => uploadFile('/shape/analyze', filePath),
  saveShape: (data) => request({ url: '/shape/save', method: 'POST', data }),
  getMetabolism: () => request({ url: '/profile/metabolism' }),

  // 昨日营养补偿：第二天登录弹窗 / 用户确认
  getCompensationPrompt: () => request({ url: '/compensation/prompt' }),
  decideCompensation: (accept) => request({
    url: '/compensation/decide',
    method: 'POST',
    data: { accept: !!accept }
  }),

  // 运动消耗
  getExerciseOverview: () => request({ url: '/exercise/overview' }),
  getExerciseSettings: () => request({ url: '/exercise/settings' }),
  saveExerciseSettings: (data) => request({ url: '/exercise/settings', method: 'PUT', data }),
  addExerciseLog: (data) => request({ url: '/exercise/logs', method: 'POST', data }),
  deleteExerciseLog: (id) => request({ url: '/exercise/logs/' + id, method: 'DELETE' }),

  // 健康评测
  getAssessments: () => request({ url: '/assessment' }),
  getAssessment: (key) => request({ url: '/assessment/' + key }),
  submitAssessment: (key, data) => request({ url: '/assessment/' + key, method: 'POST', data }),
  getAssessmentHistory: (key) => request({ url: '/assessment/' + key + '/history' }),

  // 拍照识别
  recognizeImage: (filePath) => uploadImage(filePath),
  getRecognitionHistory: (limit) => request({ url: '/recognition/history', data: { limit: limit || 20 } }),
  correctRecognition: (id, data) => request({ url: '/recognition/' + id + '/correct', method: 'PUT', data }),
  getFavorites: () => request({ url: '/favorites' }),
  addFavorite: (data) => request({ url: '/favorites', method: 'POST', data }),
  deleteFavorite: (id) => request({ url: '/favorites/' + id, method: 'DELETE' }),
  getBarcode: (code) => request({ url: '/barcode/' + code }),

  // 饮食计划与营养报告
  getDietPlans: (day) => request({ url: '/diet/plans', data: { day: day || '' } }),
  generateDietPlan: (data) => request({ url: '/diet/plans/generate', method: 'POST', data }),
  applyDietPlan: (id) => request({ url: '/diet/plans/' + id + '/apply', method: 'POST' }),
  deleteDietPlan: (id) => request({ url: '/diet/plans/' + id, method: 'DELETE' }),
  getDailyReport: () => request({ url: '/reports/daily' }),
  getWeeklyReport: () => request({ url: '/reports/weekly' }),
  getMonthlyReport: () => request({ url: '/reports/monthly' }),
  getReportShareText: (period) => request({ url: '/reports/share-text', data: { period: period || 'weekly' } }),
  getCurrentWeather: (lat, lon, region) => request({
    url: '/weather/current',
    data: region
      ? { province: region.province || '', city: region.city || '', district: region.district || '' }
      : (lat && lon ? { lat, lon } : {}),
    skipAuthRedirect: true,
    silentNetworkToast: true
  }),
  getSeasonalRecommendations: (params) => request({ url: '/seasonal/recommendations', data: params || {}, silentNetworkToast: true }),

  // 订阅消息
  getNotificationConfig: () => request({ url: '/notifications/config' }),
  saveNotificationSubscriptions: (items) => request({ url: '/notifications/subscribe', method: 'POST', data: { items } }),

  // 社区：发帖 / 点赞 / 评论 / 分享 / 排行榜
  getCommunityPosts: (params) => request({ url: '/community/posts', data: params }),
  createCommunityPost: (data) => request({ url: '/community/posts', method: 'POST', data }),
  deleteCommunityPost: (id) => request({ url: '/community/posts/' + id, method: 'DELETE' }),
  likeCommunityPost: (id) => request({ url: '/community/posts/' + id + '/like', method: 'POST' }),
  shareCommunityPost: (id) => request({ url: '/community/posts/' + id + '/share', method: 'POST' }),
  getCommunityComments: (id) => request({ url: '/community/posts/' + id + '/comments' }),
  addCommunityComment: (id, content, parentId, imageUrl) => request({
    url: '/community/posts/' + id + '/comments',
    method: 'POST',
    data: { content, imageUrl: imageUrl || '', parentId: parentId || null }
  }),
  getCommunityNotifications: (limit) => request({ url: '/community/notifications', data: { limit: limit || 50 } }),
  readCommunityNotifications: (id) => request({ url: '/community/notifications/read', method: 'POST', data: id ? { id } : {} }),
  reportCommunity: (data) => request({ url: '/community/reports', method: 'POST', data }),
  getCommunityRank: (params) => request({ url: '/community/rank', data: params || {} }),
  getCommunityRankHistory: (limit) => request({
    url: '/community/rank/history',
    data: { limit: limit || 30 }
  }),
  getCommunityMy: (params) => request({ url: '/community/my', data: params }),
  getSocialStats: () => request({ url: '/community/social/me' }),
  getUserProfile: (id, params) => request({ url: '/community/users/' + id, data: params || {} }),
  getFollowers: () => request({ url: '/community/followers' }),
  readFollowers: () => request({ url: '/community/followers/read', method: 'POST' }),
  followUser: (id) => request({ url: '/community/users/' + id + '/follow', method: 'POST' }),
  setFriendRemark: (id, remark) => request({
    url: '/community/users/' + id + '/remark',
    method: 'PUT',
    data: { remark }
  }),
  uploadCommunityImage: (filePath) => uploadFile('/community/upload', filePath),

  // 私信
  getConversations: () => request({ url: '/messages/conversations' }),
  getChatWith: (peerId) => request({ url: '/messages/with/' + peerId }),
  sendMessage: (to, content, msgType) => request({
    url: '/messages', method: 'POST', data: { to, content, msgType: msgType || 'text' }
  }),
  getUnreadMessages: () => request({ url: '/messages/unread' }),
  getChatUsers: (keyword) => request({ url: '/messages/users', data: { keyword: keyword || '' } }),
  uploadMessageImage: (filePath) => uploadFile('/community/upload', filePath),
  uploadMessageVoice: (filePath) => uploadFile('/messages/upload-voice', filePath),
  transcribeVoice: (filePath) => uploadFile('/speech/transcribe', filePath, {}, 'audio'),
  uploadMessageFile: (filePath, fileName) => uploadFile('/messages/upload-file', filePath, { name: fileName || '' }),

  // 智能问答（自然语言处理 + 大模型）
  askAi: (message) => request({ url: '/ai/chat', method: 'POST', data: { message } }),
  getAiHistory: (after, limit) => request({
    url: '/ai/history',
    data: { after: after || '', limit: limit || 60 },
    silentNetworkToast: true
  }),
  getAiStatus: () => request({ url: '/ai/status' }),

  // 营养打卡
  getCheckinSummary: () => request({ url: '/checkin/summary' }),
  doCheckin: () => request({ url: '/checkin', method: 'POST' }),
  wearBadge: (badgeKey) => request({
    url: '/checkin/badge',
    method: 'PUT',
    data: { badgeKey }
  }),
  markBadgesSeen: () => request({ url: '/checkin/badges/seen', method: 'POST' }),

  // 营养排行榜：日榜 / 历史日榜 / 日榜前十汇总总榜
  getNutritionRank: (params) => request({ url: '/rank/nutrition', data: params || {} }),
  getNutritionRankHistory: (limit) => request({
    url: '/rank/nutrition/history',
    data: { limit: limit || 30 }
  }),
  getNutritionRankTotal: (days) => request({
    url: '/rank/nutrition/total',
    data: { days: days || 30 }
  }),

  // 饮食预算与套餐
  getBudgetSummary: (mealType) => request({ url: '/budget/summary', data: { mealType: mealType || 'lunch' } }),
  getBudgetPackages: (mealType) => request({ url: '/budget/packages', data: { mealType: mealType || 'lunch' } }),
  saveMealBudget: (budget) => request({
    url: '/budget',
    method: 'PUT',
    data: budget && typeof budget === 'object' ? budget : { budget }
  }),
  applyBudgetPackage: (mealType, style) => request({
    url: '/budget/apply', method: 'POST', data: { mealType, style }
  })
};
