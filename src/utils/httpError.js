import i18n from '@/i18n'

/**
 * Turns whatever a failed request gave into an answer like the ones of the API: {data: {error, data: message}},
 * so callers can always rely on res.data.data
 * @param err error of axios (no answer or HTTP status is not 2xx), or an answer that is not from the API
 */
export default function (err) {
  const response = err.response
  if (response && response.data && typeof response.data.data === 'string') {
    return response
  }
  // el-upload has the status in the error itself
  const status = (response || err).status
  let message
  if (status === 413) {
    message = i18n.t('m.File_Too_Large')
  } else if (status) {
    message = i18n.t('m.Server_Error') + ' (' + status + ')'
  } else {
    message = i18n.t('m.Network_Error')
  }
  return {...response, data: {error: 'http-error', data: message}}
}
