import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import BanklineSupplementView from '@/views/BanklineSupplementView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 岸线补测现场视图是固定路径，必须排在动态模块路由之前。
    {
      path: '/bankline_supplement/live',
      name: 'bankline-supplement-live',
      component: BanklineSupplementView,
      props: (route) => ({ cardId: route.query.card }),
    },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
