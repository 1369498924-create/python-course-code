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

// 所有接口的统一出口：先等后端地址探测完成，再带上 token 发请求；
// 文件里下面那 90 多个 API 全部转调这里，所以超时、鉴权头、错误格式只需在这维护一份。
// 方法：统一出口：先等后端地址探测完成，拼 baseUrl 与 Bearer token，60 秒超时，错误统一成中文提示，90 多个 API 都走这一处。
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
  // POST /auth/register 注册账号，成功后后端直接返回 token，前端注册完即当登录。
  register: (data) => request({ url: '/auth/register', method: 'POST', data, skipAuthRedirect: true }),
  // POST /auth/wechat-login 微信一键登录：传 wx.login 拿到的 code，后端换 openid 并自动建号或登录。
  wechatLogin: (data) => request({ url: '/auth/wechat-login', method: 'POST', data, skipAuthRedirect: true }),
  // POST /auth/bind-wechat 把微信绑定到当前账号密码账号上。
  bindWechat: (code) => request({ url: '/auth/bind-wechat', method: 'POST', data: { code }, skipAuthRedirect: true }),
  // GET /auth/bindings 查询当前账号的绑定状态（账号名 + 是否已绑微信）。
  getWechatBindings: () => request({ url: '/auth/bindings', skipAuthRedirect: true }),
  // GET /auth/wechat-status 查后端微信登录是否可用，登录页据此决定微信按钮是能点还是置灰。
  getWechatStatus: () => request({ url: '/auth/wechat-status', skipAuthRedirect: true }),
  // POST /auth/forgot-password 输入账号名申请验证码（非生产环境会把验证码直接回前端便于自测）。
  forgotPassword: (username) => request({ url: '/auth/forgot-password', method: 'POST', data: { username }, skipAuthRedirect: true }),
  // POST /auth/reset-password 用验证码重置密码。
  resetPassword: (data) => request({ url: '/auth/reset-password', method: 'POST', data, skipAuthRedirect: true }),
  // POST /auth/change-password 已登录状态下改密码，需要先校验原密码。
  changePassword: (data) => request({ url: '/auth/change-password', method: 'POST', data }),
  // DELETE /auth/account 注销账号，需再次输入密码确认，后端会清掉该用户全部业务数据。
  deleteAccount: (password) => request({ url: '/auth/account', method: 'DELETE', data: { password } }),

  // 健康档案
  getProfile: () => request({ url: '/profile' }),
  // PUT /profile 保存整份健康档案（身体数据、饮食偏好、疾病、预算等）。
  updateProfile: (data) => request({ url: '/profile', method: 'PUT', data }),
  // PUT /profile/nickname 单独改昵称。
  updateNickname: (nickname) => request({
    url: '/profile/nickname',
    method: 'PUT',
    data: { nickname }
  }),
  // GET /profile/health-options 取疾病、过敏原、特殊人群、饮食风格的可选清单，资料页多选用。
  getHealthOptions: () => request({ url: '/profile/health-options' }),
  // GET /profile/visitors 分页取主页访客记录。
  getProfileVisitors: (params) => request({ url: '/profile/visitors', data: params || {} }),
  // DELETE /profile/visitors 清空自己的主页访客记录。
  clearProfileVisitors: () => request({ url: '/profile/visitors', method: 'DELETE' }),
  // PUT /profile/privacy 打开或关闭访客隐身，隐身时看别人主页不留痕。
  setProfilePrivacy: (incognito) => request({
    url: '/profile/privacy',
    method: 'PUT',
    data: { incognito: !!incognito }
  }),
  // GET /profile/settings 读取隐私设置（是否显示学号、是否允许陌生人私信等）。
  getPrivacySettings: () => request({ url: '/profile/settings' }),
  // PUT /profile/settings 保存隐私设置。
  updatePrivacySettings: (data) => request({
    url: '/profile/settings',
    method: 'PUT',
    data: data || {}
  }),
  // 上传并保存头像（服务端会压缩再落盘，返回可访问地址）。
  uploadAvatar: (filePath) => uploadFile('/profile/avatar', filePath),

  // 主页装扮：预设主题与自定义壁纸
  getHomeTheme: () => request({ url: '/profile/theme' }),
  // GET /home/warm-message 取首页问候语，免登录调用，失败也不弹网络错误。
  getWarmMessage: () => request({
    url: '/home/warm-message',
    skipAuthRedirect: true,
    silentNetworkToast: true
  }),
  // PUT /profile/theme 保存首页装扮主题（预设主题或自定义配色）。
  updateHomeTheme: (data) => request({
    url: '/profile/theme',
    method: 'PUT',
    data: data || {}
  }),
  // 上传首页主题用的背景图。
  uploadHomeThemeImage: (filePath) => uploadFile('/profile/theme-image', filePath),
  // GET /profile/wallpaper 取“我的”页头部壁纸配置。
  getProfileWallpaper: () => request({ url: '/profile/wallpaper' }),
  // PUT /profile/wallpaper 设置头部壁纸，只接受本地上传过的路径。
  updateProfileWallpaper: (imageUrl) => request({
    url: '/profile/wallpaper',
    method: 'PUT',
    data: { imageUrl: imageUrl || '' }
  }),
  // DELETE /profile/wallpaper 恢复默认头部显示。
  clearProfileWallpaper: () => request({ url: '/profile/wallpaper', method: 'DELETE' }),

  // 食堂菜品
  getDishes: (params) => request({ url: '/dishes', data: params }),
  // POST /dishes/thumbs 按编号批量取菜品缩略图（base64），列表页一次取齐不用逐张请求。
  getDishThumbs: (ids) => request({ url: '/dishes/thumbs', method: 'POST', data: { ids } }),
  // GET /dishes/suggest 菜名联想：输入一半就给出候选，支持拼音。
  suggestDishes: (q) => request({ url: '/dishes/suggest', data: { q } }),
  // GET /dishes/{id} 取单道菜详情（营养、份量、价格、标签）。
  getDishDetail: (id) => request({ url: '/dishes/' + id }),
  // GET /dishes/meta 取筛选口径（种类、营养标签、过敏原、特殊人群）及各自菜数。
  getDishMeta: () => request({ url: '/dishes/meta' }),
  // POST /dishes/submissions 提交新菜品给管理员审核，通过后进入正式菜品库。
  submitDish: (data) => request({ url: '/dishes/submissions', method: 'POST', data }),
  // GET /dishes/submissions/mine 查看自己提交过的菜品及审核状态。
  getMyDishSubmissions: () => request({ url: '/dishes/submissions/mine' }),

  // 饮食记录
  getMeals: (params) => request({ url: '/meals', data: params }),
  // POST /meals 记录一餐：菜品、克重、餐次一起提交，后端折算营养并写主表与明细。
  createMeal: (data) => request({ url: '/meals', method: 'POST', data }),
  // DELETE /meals/{id} 删除本人某条用餐记录。
  deleteMeal: (id) => request({ url: '/meals/' + id, method: 'DELETE' }),

  // 统计
  getDailyStats: () => request({ url: '/stats/daily' }),
  // GET /stats/weekly 取近 7 天热量趋势，首页柱状图用。
  getWeeklyStats: () => request({ url: '/stats/weekly' }),

  // 推荐
  getRecommendation: (params) => request({ url: '/recommendation', data: params }),

  // 体型识别（身材拍照估算 / 保存当前与目标身材）
  getShapeOptions: () => request({ url: '/shape/options' }),
  // 上传全身照做体型分析（轮廓比例 + BMI 判断身材类型）。
  analyzeShape: (filePath) => uploadFile('/shape/analyze', filePath),
  // POST /shape/save 保存当前身材与目标身材。
  saveShape: (data) => request({ url: '/shape/save', method: 'POST', data }),
  // GET /profile/metabolism 取 BMR、TDEE、BMI、体脂率、体型等代谢结果。
  getMetabolism: () => request({ url: '/profile/metabolism' }),

  // 昨日营养补偿：第二天登录弹窗 / 用户确认
  getCompensationPrompt: () => request({ url: '/compensation/prompt' }),
  // POST /compensation/decide 用户对“昨日营养补偿”弹窗接受或拒绝，接受后当天目标会相应调整。
  decideCompensation: (accept) => request({
    url: '/compensation/decide',
    method: 'POST',
    data: { accept: !!accept }
  }),

  // 运动消耗
  getExerciseOverview: () => request({ url: '/exercise/overview' }),
  // GET /exercise/settings 取运动参数（体重、活动系数、目标）。
  getExerciseSettings: () => request({ url: '/exercise/settings' }),
  // PUT /exercise/settings 保存运动参数，保存后返回最新总览。
  saveExerciseSettings: (data) => request({ url: '/exercise/settings', method: 'PUT', data }),
  // POST /exercise/logs 新增一条运动记录，后端按运动类型算消耗。
  addExerciseLog: (data) => request({ url: '/exercise/logs', method: 'POST', data }),
  // DELETE /exercise/logs/{id} 删除本人某条运动记录。
  deleteExerciseLog: (id) => request({ url: '/exercise/logs/' + id, method: 'DELETE' }),

  // 健康评测
  getAssessments: () => request({ url: '/assessment' }),
  // GET /assessment/{key} 取某个健康评测的题目和上次成绩。
  getAssessment: (key) => request({ url: '/assessment/' + key }),
  // POST /assessment/{key} 提交答卷，返回分数、等级和建议。
  submitAssessment: (key, data) => request({ url: '/assessment/' + key, method: 'POST', data }),
  // GET /assessment/{key}/history 取该评测最近 20 次成绩，画趋势用。
  getAssessmentHistory: (key) => request({ url: '/assessment/' + key + '/history' }),

  // 拍照识别
  recognizeImage: (filePath) => uploadImage(filePath),
  // GET /recognition/history 取最近 N 条拍照识别记录。
  getRecognitionHistory: (limit) => request({ url: '/recognition/history', data: { limit: limit || 20 } }),
  // PUT /recognition/{id}/correct 纠正识别结果：填正确菜名、修正营养，可同时存入常用菜。
  correctRecognition: (id, data) => request({ url: '/recognition/' + id + '/correct', method: 'PUT', data }),
  // GET /favorites 取我的常用菜列表。
  getFavorites: () => request({ url: '/favorites' }),
  // POST /favorites 手动添加一道常用菜。
  addFavorite: (data) => request({ url: '/favorites', method: 'POST', data }),
  // DELETE /favorites/{id} 移除一条常用菜。
  deleteFavorite: (id) => request({ url: '/favorites/' + id, method: 'DELETE' }),
  // GET /barcode/{code} 条形码查包装食品营养（先查本地缓存，未命中回源 OpenFoodFacts）。
  getBarcode: (code) => request({ url: '/barcode/' + code }),

  // 饮食计划与营养报告
  getDietPlans: (day) => request({ url: '/diet/plans', data: { day: day || '' } }),
  // POST /diet/plans/generate 按目标热量和预算生成一餐搭配方案。
  generateDietPlan: (data) => request({ url: '/diet/plans/generate', method: 'POST', data }),
  // POST /diet/plans/{id}/apply 把某个计划标记为采用，并取回菜品明细用于记录。
  applyDietPlan: (id) => request({ url: '/diet/plans/' + id + '/apply', method: 'POST' }),
  // DELETE /diet/plans/{id} 删除某个饮食计划。
  deleteDietPlan: (id) => request({ url: '/diet/plans/' + id, method: 'DELETE' }),
  // GET /reports/daily 日报：当日营养汇总、健康分和建议。
  getDailyReport: () => request({ url: '/reports/daily' }),
  // GET /reports/weekly 周报：近 7 天汇总与趋势。
  getWeeklyReport: () => request({ url: '/reports/weekly' }),
  // GET /reports/monthly 月报：近 30 天汇总与趋势。
  getMonthlyReport: () => request({ url: '/reports/monthly' }),
  // GET /reports/share-text 生成可直接发社区或复制的报告文案。
  getReportShareText: (period) => request({ url: '/reports/share-text', data: { period: period || 'weekly' } }),
  // GET /weather/current 取当前天气：优先按省市定位传参，否则传经纬度；免登录、失败静默。
  getCurrentWeather: (lat, lon, region) => request({
    url: '/weather/current',
    data: region
      ? { province: region.province || '', city: region.city || '', district: region.district || '' }
      : (lat && lon ? { lat, lon } : {}),
    skipAuthRedirect: true,
    silentNetworkToast: true
  }),
  // GET /seasonal/recommendations 取当季推荐菜品清单（结合天气和健康限制）。
  getSeasonalRecommendations: (params) => request({ url: '/seasonal/recommendations', data: params || {}, silentNetworkToast: true }),

  // 订阅消息
  getNotificationConfig: () => request({ url: '/notifications/config' }),
  // POST /notifications/subscribe 保存订阅消息授权结果，后续推送按它决定发不发。
  saveNotificationSubscriptions: (items) => request({ url: '/notifications/subscribe', method: 'POST', data: { items } }),

  // 社区：发帖 / 点赞 / 评论 / 分享 / 排行榜
  getCommunityPosts: (params) => request({ url: '/community/posts', data: params }),
  // POST /community/posts 发布社区帖子（正文 + 图片 + 关联餐次/菜品）。
  createCommunityPost: (data) => request({ url: '/community/posts', method: 'POST', data }),
  // DELETE /community/posts/{id} 删除自己的帖子。
  deleteCommunityPost: (id) => request({ url: '/community/posts/' + id, method: 'DELETE' }),
  // POST /community/posts/{id}/like 点赞或取消点赞（一个接口切换两种状态）。
  likeCommunityPost: (id) => request({ url: '/community/posts/' + id + '/like', method: 'POST' }),
  // POST /community/posts/{id}/share 记录一次分享，计入热度和分享数。
  shareCommunityPost: (id) => request({ url: '/community/posts/' + id + '/share', method: 'POST' }),
  // GET /community/posts/{id}/comments 取帖子评论树（顶层评论带回复）。
  getCommunityComments: (id) => request({ url: '/community/posts/' + id + '/comments' }),
  // POST /community/posts/{id}/comments 发表评论或回复，后端会给楼主和被回复人发通知。
  addCommunityComment: (id, content, parentId, imageUrl) => request({
    url: '/community/posts/' + id + '/comments',
    method: 'POST',
    data: { content, imageUrl: imageUrl || '', parentId: parentId || null }
  }),
  // GET /community/notifications 取社区通知（评论、回复、关注）。
  getCommunityNotifications: (limit) => request({ url: '/community/notifications', data: { limit: limit || 50 } }),
  // POST /community/notifications/read 传 id 标一条，不传则全部标已读。
  readCommunityNotifications: (id) => request({ url: '/community/notifications/read', method: 'POST', data: id ? { id } : {} }),
  // POST /community/reports 举报帖子 / 评论 / 用户，进后台待处理。
  reportCommunity: (data) => request({ url: '/community/reports', method: 'POST', data }),
  // GET /community/rank 取社区榜（按热度或点赞），可指定日期。
  getCommunityRank: (params) => request({ url: '/community/rank', data: params || {} }),
  // GET /community/rank/history 取最近 N 天的榜单快照，用于前后翻看。
  getCommunityRankHistory: (limit) => request({
    url: '/community/rank/history',
    data: { limit: limit || 30 }
  }),
  // GET /community/my 分页取自己发过的帖子。
  getCommunityMy: (params) => request({ url: '/community/my', data: params }),
  // GET /community/social/me 取社交统计（粉丝、关注、获赞、主页访客）。
  getSocialStats: () => request({ url: '/community/social/me' }),
  // GET /community/users/{id} 取某个同学的主页信息和他的帖子。
  getUserProfile: (id, params) => request({ url: '/community/users/' + id, data: params || {} }),
  // GET /community/followers 取关注我的人列表（带未读新粉）。
  getFollowers: () => request({ url: '/community/followers' }),
  // POST /community/followers/read 把新粉丝标记为已读。
  readFollowers: () => request({ url: '/community/followers/read', method: 'POST' }),
  // POST /community/users/{id}/follow 关注或取消关注。
  followUser: (id) => request({ url: '/community/users/' + id + '/follow', method: 'POST' }),
  // PUT /community/users/{id}/remark 给好友设置备注名。
  setFriendRemark: (id, remark) => request({
    url: '/community/users/' + id + '/remark',
    method: 'PUT',
    data: { remark }
  }),
  // 上传社区配图，返回可访问地址。
  uploadCommunityImage: (filePath) => uploadFile('/community/upload', filePath),

  // 私信
  getConversations: () => request({ url: '/messages/conversations' }),
  // GET /messages/with/{peerId} 取与某人的私信记录（同时把对方发来的标为已读）。
  getChatWith: (peerId) => request({ url: '/messages/with/' + peerId }),
  // POST /messages 发一条私信，msgType 区分文本、图片、语音、文件。
  sendMessage: (to, content, msgType) => request({
    url: '/messages', method: 'POST', data: { to, content, msgType: msgType || 'text' }
  }),
  // GET /messages/unread 取私信未读总数，红点用。
  getUnreadMessages: () => request({ url: '/messages/unread' }),
  // GET /messages/users 搜可发起私信的用户（按昵称或账号）。
  getChatUsers: (keyword) => request({ url: '/messages/users', data: { keyword: keyword || '' } }),
  // 上传私信图片（复用社区上传接口）。
  uploadMessageImage: (filePath) => uploadFile('/community/upload', filePath),
  // 上传私信语音文件，返回地址与时长。
  uploadMessageVoice: (filePath) => uploadFile('/messages/upload-voice', filePath),
  // 上传语音并转文字（Vosk 本地识别），返回中文文本。
  transcribeVoice: (filePath) => uploadFile('/speech/transcribe', filePath, {}, 'audio'),
  // 上传私信文件，附带原文件名。
  uploadMessageFile: (filePath, fileName) => uploadFile('/messages/upload-file', filePath, { name: fileName || '' }),

  // 智能问答（自然语言处理 + 大模型）
  askAi: (message) => request({ url: '/ai/chat', method: 'POST', data: { message } }),
  // GET /ai/history 增量取问答历史（after 传上一条时间，用于轮询追加）。
  getAiHistory: (after, limit) => request({
    url: '/ai/history',
    data: { after: after || '', limit: limit || 60 },
    silentNetworkToast: true
  }),
  // GET /ai/status 取 AI 能力状态（大模型、视觉模型、知识库），问答页顶部展示。
  getAiStatus: () => request({ url: '/ai/status' }),

  // 营养打卡
  getCheckinSummary: () => request({ url: '/checkin/summary' }),
  // POST /checkin 今日打卡，返回最新连续天数与徽章结算结果。
  doCheckin: () => request({ url: '/checkin', method: 'POST' }),
  // PUT /checkin/badge 佩戴或取消佩戴某枚徽章。
  wearBadge: (badgeKey) => request({
    url: '/checkin/badge',
    method: 'PUT',
    data: { badgeKey }
  }),
  // POST /checkin/badges/seen 把新徽章标记为已展示，避免重复弹动画。
  markBadgesSeen: () => request({ url: '/checkin/badges/seen', method: 'POST' }),

  // 营养排行榜：日榜 / 历史日榜 / 日榜前十汇总总榜
  getNutritionRank: (params) => request({ url: '/rank/nutrition', data: params || {} }),
  // GET /rank/nutrition/history 取最近 N 天历史日榜。
  getNutritionRankHistory: (limit) => request({
    url: '/rank/nutrition/history',
    data: { limit: limit || 30 }
  }),
  // GET /rank/nutrition/total 取最近 N 天累计总榜。
  getNutritionRankTotal: (days) => request({
    url: '/rank/nutrition/total',
    data: { days: days || 30 }
  }),

  // 饮食预算与套餐
  getBudgetSummary: (mealType) => request({ url: '/budget/summary', data: { mealType: mealType || 'lunch' } }),
  // GET /budget/packages 按预算和餐次生成多种风格套餐候选。
  getBudgetPackages: (mealType) => request({ url: '/budget/packages', data: { mealType: mealType || 'lunch' } }),
  // PUT /budget 保存总预算或分餐预算（只传要改的项）。
  saveMealBudget: (budget) => request({
    url: '/budget',
    method: 'PUT',
    data: budget && typeof budget === 'object' ? budget : { budget }
  }),
  // POST /budget/apply 应用某个风格套餐，写成用餐记录。
  applyBudgetPackage: (mealType, style) => request({
    url: '/budget/apply', method: 'POST', data: { mealType, style }
  })
};
