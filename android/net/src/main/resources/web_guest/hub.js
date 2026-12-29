(function(){
  const ICO = {"add":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M10 2.5C10.2761 2.5 10.5 2.72386 10.5 3V9.5H17C17.2761 9.5 17.5 9.72386 17.5 10C17.5 10.2761 17.2761 10.5 17 10.5H10.5V17C10.5 17.2761 10.2761 17.5 10 17.5C9.72386 17.5 9.5 17.2761 9.5 17V10.5H3C2.72386 10.5 2.5 10.2761 2.5 10C2.5 9.72386 2.72386 9.5 3 9.5H9.5V3C9.5 2.72386 9.72386 2.5 10 2.5Z\"/></svg>","arrow_clockwise":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M4 10C4 6.68629 6.68629 4 10 4C11.7766 4 13.3732 4.77191 14.4723 6H12.5C12.2239 6 12 6.22386 12 6.5C12 6.77614 12.2239 7 12.5 7H15.5C15.7761 7 16 6.77614 16 6.5V3.5C16 3.22386 15.7761 3 15.5 3C15.2239 3 15 3.22386 15 3.5V5.10109C13.7299 3.80499 11.9591 3 10 3C6.13401 3 3 6.13401 3 10C3 13.866 6.13401 17 10 17C13.866 17 17 13.866 17 10C17 9.8191 16.9931 9.6397 16.9796 9.46207C16.9587 9.18673 16.7185 8.98049 16.4431 9.00144C16.1678 9.02239 15.9615 9.26258 15.9825 9.53793C15.9941 9.69034 16 9.84443 16 10C16 13.3137 13.3137 16 10 16C6.68629 16 4 13.3137 4 10Z\"/></svg>","arrow_download":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M15.5 16.9997C15.7761 16.9997 16 17.2236 16 17.4997C16 17.7452 15.8231 17.9494 15.5899 17.9917L15.5 17.9997H4.5C4.22386 17.9997 4 17.7759 4 17.4997C4 17.2543 4.17688 17.0501 4.41012 17.0078L4.5 16.9997H15.5ZM10.0001 2.00195C10.2456 2.00195 10.4497 2.17896 10.492 2.41222L10.5 2.5021L10.496 14.296L14.1414 10.6476C14.3148 10.4739 14.5842 10.4544 14.7792 10.5892L14.8485 10.647C15.0222 10.8204 15.0418 11.0898 14.907 11.2848L14.8492 11.3541L10.3574 15.8541C10.285 15.9267 10.1957 15.9724 10.1021 15.9911L9.99608 16.0008C9.83511 16.0008 9.69192 15.9247 9.60051 15.8065L5.14386 11.3547C4.94846 11.1595 4.94823 10.8429 5.14336 10.6475C5.3168 10.4739 5.58621 10.4544 5.78117 10.5892L5.85046 10.647L9.496 14.288L9.5 2.50181C9.50008 2.22567 9.724 2.00195 10.0001 2.00195Z\"/></svg>","arrow_upload":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M15 3.00195C15.2761 3.00195 15.5 2.7781 15.5 2.50195C15.5 2.25649 15.3231 2.05235 15.0899 2.01001L15 2.00195H4C3.72386 2.00195 3.5 2.22581 3.5 2.50195C3.5 2.74741 3.67688 2.95156 3.91012 2.9939L4 3.00195H15ZM9.50014 17.9997C9.7456 17.9997 9.9497 17.8227 9.99197 17.5895L10 17.4996L9.996 5.70574L13.6414 9.35408C13.8148 9.5278 14.0842 9.54734 14.2792 9.41252L14.3485 9.35473C14.5222 9.18132 14.5418 8.91192 14.407 8.71692L14.3492 8.64762L9.85745 4.14762C9.78495 4.07499 9.69568 4.02931 9.60207 4.01059L9.49608 4.00085C9.33511 4.00085 9.19192 4.07697 9.10051 4.19517L4.64386 8.64704C4.44846 8.84217 4.44823 9.15875 4.64336 9.35415C4.8168 9.52784 5.08621 9.54732 5.28117 9.41246L5.35046 9.35465L8.996 5.71374L9 17.4999C9.00008 17.776 9.224 17.9997 9.50014 17.9997Z\"/></svg>","attach":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M4.82816 10.4848L10.485 4.8279C11.6566 3.65633 13.5561 3.65633 14.7277 4.8279C15.8992 5.99947 15.8992 7.89897 14.7277 9.07054L8.01014 15.7881C7.42436 16.3738 6.47461 16.3738 5.88882 15.7881C5.30304 15.2023 5.30304 14.2525 5.88882 13.6667L11.8992 7.65633C12.0945 7.46106 12.0945 7.14448 11.8992 6.94922C11.704 6.75396 11.3874 6.75396 11.1921 6.94922L5.18172 12.9596C4.20541 13.9359 4.20541 15.5189 5.18172 16.4952C6.15803 17.4715 7.74094 17.4715 8.71725 16.4952L15.4348 9.77765C16.9969 8.21555 16.9969 5.68289 15.4348 4.12079C13.8727 2.55869 11.34 2.55869 9.77791 4.12079L4.12106 9.77765C3.92579 9.97291 3.92579 10.2895 4.12106 10.4848C4.31632 10.68 4.6329 10.68 4.82816 10.4848Z\"/></svg>","checkmark":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M3.37371 10.1678C3.19025 9.96143 2.87421 9.94284 2.66782 10.1263C2.46143 10.3098 2.44284 10.6258 2.6263 10.8322L6.6263 15.3322C6.81743 15.5472 7.15013 15.557 7.35356 15.3536L17.8536 4.85355C18.0488 4.65829 18.0488 4.34171 17.8536 4.14645C17.6583 3.95118 17.3417 3.95118 17.1465 4.14645L7.02141 14.2715L3.37371 10.1678Z\"/></svg>","chevron_left":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M12.3534 15.8537C12.1585 16.0493 11.8419 16.0499 11.6463 15.855L6.16178 10.39C5.94607 10.1751 5.94607 9.82574 6.16178 9.6108L11.6463 4.14582C11.8419 3.9509 12.1585 3.95147 12.3534 4.14708C12.5483 4.34269 12.5477 4.65927 12.3521 4.85418L7.18753 10.0004L12.3521 15.1466C12.5477 15.3415 12.5483 15.6581 12.3534 15.8537Z\"/></svg>","copy":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M7 7H5.5C4.67157 7 4 7.67157 4 8.5V14.5C4 15.3284 4.67157 16 5.5 16H9.5C10.1529 16 10.707 15.5823 10.9131 15H11.9502C11.7186 16.1411 10.7095 17 9.5 17H5.5C4.11929 17 3 15.8807 3 14.5V8.5C3 7.11929 4.11929 6 5.5 6H7V7ZM14.5 3C15.8807 3 17 4.11929 17 5.5V11.5C17 12.8807 15.8807 14 14.5 14H10.5C9.11929 14 8 12.8807 8 11.5V5.5C8 4.11929 9.11929 3 10.5 3H14.5ZM10.5 4C9.67157 4 9 4.67157 9 5.5V11.5C9 12.3284 9.67157 13 10.5 13H14.5C15.3284 13 16 12.3284 16 11.5V5.5C16 4.67157 15.3284 4 14.5 4H10.5Z\"/></svg>","delete":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M8.5 4H11.5C11.5 3.17157 10.8284 2.5 10 2.5C9.17157 2.5 8.5 3.17157 8.5 4ZM7.5 4C7.5 2.61929 8.61929 1.5 10 1.5C11.3807 1.5 12.5 2.61929 12.5 4H17.5C17.7761 4 18 4.22386 18 4.5C18 4.77614 17.7761 5 17.5 5H16.4456L15.2521 15.3439C15.0774 16.8576 13.7957 18 12.2719 18H7.72813C6.20431 18 4.92256 16.8576 4.7479 15.3439L3.55437 5H2.5C2.22386 5 2 4.77614 2 4.5C2 4.22386 2.22386 4 2.5 4H7.5ZM5.74131 15.2292C5.85775 16.2384 6.71225 17 7.72813 17H12.2719C13.2878 17 14.1422 16.2384 14.2587 15.2292L15.439 5H4.56101L5.74131 15.2292ZM8.5 7.5C8.77614 7.5 9 7.72386 9 8V14C9 14.2761 8.77614 14.5 8.5 14.5C8.22386 14.5 8 14.2761 8 14V8C8 7.72386 8.22386 7.5 8.5 7.5ZM12 8C12 7.72386 11.7761 7.5 11.5 7.5C11.2239 7.5 11 7.72386 11 8V14C11 14.2761 11.2239 14.5 11.5 14.5C11.7761 14.5 12 14.2761 12 14V8Z\"/></svg>","desktop":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M4 2C2.89543 2 2 2.89543 2 4V13C2 14.1046 2.89543 15 4 15H7V17H5.5C5.22386 17 5 17.2239 5 17.5C5 17.7761 5.22386 18 5.5 18H14.5C14.7761 18 15 17.7761 15 17.5C15 17.2239 14.7761 17 14.5 17H13V15H16C17.1046 15 18 14.1046 18 13V4C18 2.89543 17.1046 2 16 2H4ZM12 15V17H8V15H12ZM3 4C3 3.44772 3.44772 3 4 3H16C16.5523 3 17 3.44772 17 4V13C17 13.5523 16.5523 14 16 14H4C3.44772 14 3 13.5523 3 13V4Z\"/></svg>","dismiss":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M4.08859 4.21569L4.14645 4.14645C4.32001 3.97288 4.58944 3.9536 4.78431 4.08859L4.85355 4.14645L10 9.293L15.1464 4.14645C15.32 3.97288 15.5894 3.9536 15.7843 4.08859L15.8536 4.14645C16.0271 4.32001 16.0464 4.58944 15.9114 4.78431L15.8536 4.85355L10.707 10L15.8536 15.1464C16.0271 15.32 16.0464 15.5894 15.9114 15.7843L15.8536 15.8536C15.68 16.0271 15.4106 16.0464 15.2157 15.9114L15.1464 15.8536L10 10.707L4.85355 15.8536C4.67999 16.0271 4.41056 16.0464 4.21569 15.9114L4.14645 15.8536C3.97288 15.68 3.9536 15.4106 4.08859 15.2157L4.14645 15.1464L9.293 10L4.14645 4.85355C3.97288 4.67999 3.9536 4.41056 4.08859 4.21569L4.14645 4.14645L4.08859 4.21569Z\"/></svg>","document":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M6 2C4.89543 2 4 2.89543 4 4V16C4 17.1046 4.89543 18 6 18H14C15.1046 18 16 17.1046 16 16V7.41421C16 7.01639 15.842 6.63486 15.5607 6.35355L11.6464 2.43934C11.3651 2.15804 10.9836 2 10.5858 2H6ZM5 4C5 3.44772 5.44772 3 6 3H10V6.5C10 7.32843 10.6716 8 11.5 8H15V16C15 16.5523 14.5523 17 14 17H6C5.44772 17 5 16.5523 5 16V4ZM14.7929 7H11.5C11.2239 7 11 6.77614 11 6.5V3.20711L14.7929 7Z\"/></svg>","document_pdf":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M3 12C4.10457 12 5 12.8954 5 14C5 15.1046 4.10457 16 3 16H2V17.5C2 17.7761 1.77614 18 1.5 18C1.22386 18 1 17.7761 1 17.5V12.5C1 12.2239 1.22386 12 1.5 12H3ZM2 15H3C3.55228 15 4 14.5523 4 14C4 13.4477 3.55228 13 3 13H2V15ZM8 12C9.10457 12 10 12.8954 10 14V16C10 17.1046 9.10457 18 8 18H6.5C6.22386 18 6 17.7761 6 17.5V12.5C6 12.2239 6.22386 12 6.5 12H8ZM7 17H8C8.55228 17 9 16.5523 9 16V14C9 13.4477 8.55228 13 8 13H7V17ZM14.1006 12.0098C14.3286 12.0563 14.5 12.2583 14.5 12.5C14.5 12.7417 14.3286 12.9437 14.1006 12.9902L14 13H12V14.5H13.5C13.7761 14.5 14 14.7239 14 15C14 15.2761 13.7761 15.5 13.5 15.5H12V17.5C12 17.7761 11.7761 18 11.5 18C11.2239 18 11 17.7761 11 17.5V12.5C11 12.2239 11.2239 12 11.5 12H14L14.1006 12.0098ZM10.5859 2C10.9837 2.00004 11.3652 2.15818 11.6465 2.43945L15.5605 6.35352C15.8418 6.63478 16 7.01629 16 7.41406V16C16 17.1046 15.1046 18 14 18H12.9131C12.9685 17.8435 13 17.6755 13 17.5V17H14C14.5523 17 15 16.5523 15 16V13.6143C15.3063 13.3403 15.5 12.9436 15.5 12.5C15.5 12.0562 15.3063 11.6584 15 11.3838V8H11.5C10.6716 8 10 7.32843 10 6.5V3H6C5.44772 3 5 3.44772 5 4V11.6318C4.71042 11.3921 4.37137 11.211 4 11.1055V4C4 2.89543 4.89543 2 6 2H10.5859ZM11 6.5C11 6.77614 11.2239 7 11.5 7H14.793L11 3.20703V6.5Z\"/></svg>","error_circle":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M10 2C14.4183 2 18 5.58172 18 10C18 14.4183 14.4183 18 10 18C5.58172 18 2 14.4183 2 10C2 5.58172 5.58172 2 10 2ZM10 3C6.13401 3 3 6.13401 3 10C3 13.866 6.13401 17 10 17C13.866 17 17 13.866 17 10C17 6.13401 13.866 3 10 3ZM10 12.5C10.4142 12.5 10.75 12.8358 10.75 13.25C10.75 13.6642 10.4142 14 10 14C9.58579 14 9.25 13.6642 9.25 13.25C9.25 12.8358 9.58579 12.5 10 12.5ZM10 6C10.2455 6 10.4496 6.17688 10.4919 6.41012L10.5 6.5V11C10.5 11.2761 10.2761 11.5 10 11.5C9.75454 11.5 9.55039 11.3231 9.50806 11.0899L9.5 11V6.5C9.5 6.22386 9.72386 6 10 6Z\"/></svg>","folder":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M4.5 3C3.11929 3 2 4.11929 2 5.5V14.5C2 15.8807 3.11929 17 4.5 17H15.5C16.8807 17 18 15.8807 18 14.5V7.5C18 6.11929 16.8807 5 15.5 5H9.70711L8.21967 3.51256C7.89148 3.18437 7.44636 3 6.98223 3H4.5ZM3 5.5C3 4.67157 3.67157 4 4.5 4H6.98223C7.18115 4 7.37191 4.07902 7.51256 4.21967L8.79289 5.5L7.43934 6.85355C7.34557 6.94732 7.21839 7 7.08579 7H3V5.5ZM3 8H7.08579C7.48361 8 7.86514 7.84196 8.14645 7.56066L9.70711 6H15.5C16.3284 6 17 6.67157 17 7.5V14.5C17 15.3284 16.3284 16 15.5 16H4.5C3.67157 16 3 15.3284 3 14.5V8Z\"/></svg>","folder_open":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M3.00026 5.5V12.1041L4.50091 9.50488C5.03681 8.57668 6.02719 8.00488 7.09898 8.00488L15.0003 8.00488V7.5C15.0003 6.67157 14.3287 6 13.5003 6H9.50026C9.36765 6 9.24047 5.94732 9.1467 5.85355L7.4396 4.14645C7.34583 4.05268 7.21865 4 7.08604 4H4.50026C3.67183 4 3.00026 4.67157 3.00026 5.5ZM4.28361 15.9845C4.35498 15.9947 4.42844 16 4.50373 16H13.9012C14.6157 16 15.276 15.6188 15.6332 15L17.7955 11.2549C18.3728 10.2549 17.6511 9.00488 16.4964 9.00488L7.09898 9.00488C6.38445 9.00488 5.7242 9.38608 5.36694 10.0049L3.20469 13.75C2.78223 14.4817 3.0553 15.3473 3.68462 15.7591C3.86197 15.8742 4.06517 15.9529 4.28361 15.9845ZM2.00026 14.4607V5.5C2.00026 4.11929 3.11955 3 4.50026 3H7.08604C7.48387 3 7.8654 3.15804 8.1467 3.43934L9.70736 5H13.5003C14.881 5 16.0003 6.11929 16.0003 7.5V8.00488H16.4964C18.4209 8.00488 19.6237 10.0882 18.6615 11.7549L16.4992 15.5C15.9633 16.4282 14.973 17 13.9012 17H4.50026C4.4378 17 4.37588 16.9977 4.31457 16.9932C3.75344 16.9527 3.26124 16.7329 2.87665 16.4011C2.36561 15.9642 2.03283 15.3249 2.00252 14.6073C2.00031 14.5586 1.99955 14.5097 2.00026 14.4607Z\"/></svg>","folder_zip":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M6.98242 3C7.44648 3.00005 7.89158 3.18455 8.21973 3.5127L9.70703 5H15.5C16.8807 5 18 6.11929 18 7.5V14.5C18 15.8807 16.8807 17 15.5 17H15V17.5381C15 17.793 14.793 18 14.5381 18H11.4619L11.3682 17.9902C11.1581 17.947 11 17.761 11 17.5381V17H4.5C3.11929 17 2 15.8807 2 14.5V5.5C2 4.11929 3.11929 3 4.5 3H6.98242ZM13 13C12.4477 13 12 13.4477 12 14V17H14V14C14 13.4477 13.5523 13 13 13ZM8.14648 7.56055C7.86522 7.84182 7.48371 7.99996 7.08594 8H3V14.5C3 15.3284 3.67157 16 4.5 16H11V14C11 12.8954 11.8954 12 13 12C14.1046 12 15 12.8954 15 14V16H15.5C16.3284 16 17 15.3284 17 14.5V7.5C17 6.67157 16.3284 6 15.5 6H9.70703L8.14648 7.56055ZM13 12H11.5C11.2239 12 11 11.7761 11 11.5C11 11.2239 11.2239 11 11.5 11H13V12ZM14.5 10C14.7761 10 15 10.2239 15 10.5C15 10.7761 14.7761 11 14.5 11H13V10H14.5ZM13 10H11.5C11.2239 10 11 9.77614 11 9.5C11 9.22386 11.2239 9 11.5 9H13V10ZM14.5 8C14.7761 8 15 8.22386 15 8.5C15 8.77614 14.7761 9 14.5 9H13V8H14.5ZM13 8H11.5C11.2239 8 11 7.77614 11 7.5C11 7.22386 11.2239 7 11.5 7H13V8ZM4.5 4C3.67157 4 3 4.67157 3 5.5V7H7.08594C7.21849 6.99996 7.34572 6.94725 7.43945 6.85352L8.79297 5.5L7.5127 4.21973C7.37209 4.07912 7.18127 4.00005 6.98242 4H4.5Z\"/></svg>","globe":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M10 18C14.4183 18 18 14.4183 18 10C18 5.58172 14.4183 2 10 2C5.58172 2 2 5.58172 2 10C2 14.4183 5.58172 18 10 18ZM10 3C10.6568 3 11.4068 3.59025 12.0218 4.90814C12.2393 5.37419 12.4283 5.90978 12.5806 6.5H7.41936C7.57172 5.90978 7.76073 5.37419 7.97822 4.90814C8.59323 3.59025 9.34315 3 10 3ZM7.07203 4.48526C6.79564 5.07753 6.56498 5.75696 6.38931 6.5H3.93648C4.77295 5.05399 6.11182 3.93497 7.71442 3.38163C7.47297 3.71222 7.25828 4.08617 7.07203 4.48526ZM6.19265 7.5C6.06723 8.28832 6 9.12934 6 10C6 10.8707 6.06723 11.7117 6.19265 12.5H3.45963C3.16268 11.7236 3 10.8808 3 10C3 9.1192 3.16268 8.2764 3.45963 7.5H6.19265ZM6.38931 13.5C6.56498 14.243 6.79564 14.9225 7.07203 15.5147C7.25828 15.9138 7.47297 16.2878 7.71442 16.6184C6.11182 16.065 4.77295 14.946 3.93648 13.5H6.38931ZM7.41936 13.5H12.5806C12.4283 14.0902 12.2393 14.6258 12.0218 15.0919C11.4068 16.4097 10.6568 17 10 17C9.34315 17 8.59323 16.4097 7.97822 15.0919C7.76073 14.6258 7.57172 14.0902 7.41936 13.5ZM12.7938 12.5H7.20617C7.07345 11.7253 7 10.8833 7 10C7 9.11669 7.07345 8.27472 7.20617 7.5H12.7938C12.9266 8.27472 13 9.11669 13 10C13 10.8833 12.9266 11.7253 12.7938 12.5ZM13.6107 13.5H16.0635C15.2271 14.946 13.8882 16.065 12.2856 16.6184C12.527 16.2878 12.7417 15.9138 12.928 15.5147C13.2044 14.9225 13.435 14.243 13.6107 13.5ZM16.5404 12.5H13.8074C13.9328 11.7117 14 10.8707 14 10C14 9.12934 13.9328 8.28832 13.8074 7.5H16.5404C16.8373 8.2764 17 9.1192 17 10C17 10.8808 16.8373 11.7236 16.5404 12.5ZM12.2856 3.38163C13.8882 3.93497 15.2271 5.05399 16.0635 6.5H13.6107C13.435 5.75696 13.2044 5.07753 12.928 4.48526C12.7417 4.08617 12.527 3.71222 12.2856 3.38163Z\"/></svg>","image":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M14 7.5C14 8.32843 13.3284 9 12.5 9C11.6716 9 11 8.32843 11 7.5C11 6.67157 11.6716 6 12.5 6C13.3284 6 14 6.67157 14 7.5ZM13 7.5C13 7.22386 12.7761 7 12.5 7C12.2239 7 12 7.22386 12 7.5C12 7.77614 12.2239 8 12.5 8C12.7761 8 13 7.77614 13 7.5ZM3 6C3 4.34315 4.34315 3 6 3H14C15.6569 3 17 4.34315 17 6V14C17 15.6569 15.6569 17 14 17H6C4.34315 17 3 15.6569 3 14V6ZM6 4C4.89543 4 4 4.89543 4 6V14C4 14.3726 4.10191 14.7215 4.27937 15.0201L8.94868 10.432C9.53227 9.85859 10.4677 9.85859 11.0513 10.432L15.7206 15.0201C15.8981 14.7215 16 14.3726 16 14V6C16 4.89543 15.1046 4 14 4H6ZM6 16H14C14.3692 16 14.7149 15.9 15.0118 15.7256L10.3504 11.1453C10.1559 10.9542 9.84409 10.9542 9.64956 11.1453L4.98824 15.7256C5.28505 15.9 5.63085 16 6 16Z\"/></svg>","laptop":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M3 7C3 5.89543 3.89543 5 5 5H15C16.1046 5 17 5.89543 17 7V12C17 13.1046 16.1046 14 15 14H5C3.89543 14 3 13.1046 3 12V7ZM5 6C4.44772 6 4 6.44772 4 7V12C4 12.5523 4.44772 13 5 13H15C15.5523 13 16 12.5523 16 12V7C16 6.44772 15.5523 6 15 6H5ZM2 15.5C2 15.2239 2.22386 15 2.5 15H17.5C17.7761 15 18 15.2239 18 15.5C18 15.7761 17.7761 16 17.5 16H2.5C2.22386 16 2 15.7761 2 15.5Z\"/></svg>","link_dismiss":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M8 4C8.27614 4 8.5 4.22386 8.5 4.5C8.5 4.74546 8.32312 4.94961 8.08988 4.99194L8 5H6C4.34315 5 3 6.34315 3 8C3 9.59058 4.23784 10.892 5.80275 10.9936L6 11H8C8.27614 11 8.5 11.2239 8.5 11.5C8.5 11.7455 8.32312 11.9496 8.08988 11.9919L8 12H6C3.79086 12 2 10.2091 2 8C2 5.8645 3.67346 4.11986 5.78053 4.00592L6 4H8ZM14 4C16.2091 4 18 5.79086 18 8C18 8.68859 17.826 9.33654 17.5196 9.90229C17.242 9.71965 16.947 9.56146 16.6375 9.43079C16.8687 9.00552 17 8.5181 17 8C17 6.40942 15.7622 5.10795 14.1973 5.00638L14 5H12C11.7239 5 11.5 4.77614 11.5 4.5C11.5 4.25454 11.6769 4.05039 11.9101 4.00806L12 4H14ZM6 7.5H14C14.2761 7.5 14.5 7.72386 14.5 8C14.5 8.24546 14.3231 8.44961 14.0899 8.49194L14 8.5H6C5.72386 8.5 5.5 8.27614 5.5 8C5.5 7.75454 5.67688 7.55039 5.91012 7.50806L6 7.5ZM19 14.5C19 16.9853 16.9853 19 14.5 19C12.0147 19 10 16.9853 10 14.5C10 12.0147 12.0147 10 14.5 10C16.9853 10 19 12.0147 19 14.5ZM16.2678 13.4393C16.463 13.2441 16.463 12.9275 16.2678 12.7322C16.0725 12.537 15.7559 12.537 15.5607 12.7322L14.5 13.7929L13.4393 12.7322C13.2441 12.537 12.9275 12.537 12.7322 12.7322C12.537 12.9275 12.537 13.2441 12.7322 13.4393L13.7929 14.5L12.7322 15.5607C12.537 15.7559 12.537 16.0725 12.7322 16.2678C12.9275 16.463 13.2441 16.463 13.4393 16.2678L14.5 15.2071L15.5607 16.2678C15.7559 16.463 16.0725 16.463 16.2678 16.2678C16.463 16.0725 16.463 15.7559 16.2678 15.5607L15.2071 14.5L16.2678 13.4393Z\"/></svg>","lock_closed":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M10 1C12.2091 1 14 2.79086 14 5V7.0498C15.1411 7.28142 16 8.29051 16 9.5V15.5C16 16.8807 14.8807 18 13.5 18H6.5C5.11929 18 4 16.8807 4 15.5V9.5C4 8.29051 4.85886 7.28142 6 7.0498V5C6 2.79086 7.79086 1 10 1ZM6.5 8C5.67157 8 5 8.67157 5 9.5V15.5C5 16.3284 5.67157 17 6.5 17H13.5C14.3284 17 15 16.3284 15 15.5V9.5C15 8.67157 14.3284 8 13.5 8H6.5ZM10 11.5C10.5523 11.5 11 11.9477 11 12.5C11 13.0523 10.5523 13.5 10 13.5C9.44772 13.5 9 13.0523 9 12.5C9 11.9477 9.44772 11.5 10 11.5ZM10 2C8.34315 2 7 3.34315 7 5V7H13V5C13 3.34315 11.6569 2 10 2Z\"/></svg>","more_horizontal":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M6.25 10C6.25 10.6904 5.69036 11.25 5 11.25C4.30964 11.25 3.75 10.6904 3.75 10C3.75 9.30964 4.30964 8.75 5 8.75C5.69036 8.75 6.25 9.30964 6.25 10ZM11.25 10C11.25 10.6904 10.6904 11.25 10 11.25C9.30964 11.25 8.75 10.6904 8.75 10C8.75 9.30964 9.30964 8.75 10 8.75C10.6904 8.75 11.25 9.30964 11.25 10ZM15 11.25C15.6904 11.25 16.25 10.6904 16.25 10C16.25 9.30964 15.6904 8.75 15 8.75C14.3096 8.75 13.75 9.30964 13.75 10C13.75 10.6904 14.3096 11.25 15 11.25Z\"/></svg>","music_note_2":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M14.7017 2.2259C15.3457 2.02468 16 2.50574 16 3.18038V13.5003C16 14.881 14.8807 16.0003 13.5 16.0003C12.1193 16.0003 11 14.881 11 13.5003C11 12.1196 12.1193 11.0003 13.5 11.0003C14.0628 11.0003 14.5822 11.1863 15 11.5001V6.18038L8 8.36789V15.5003C8 16.881 6.88071 18.0003 5.5 18.0003C4.11929 18.0003 3 16.881 3 15.5003C3 14.1196 4.11929 13.0003 5.5 13.0003C6.0628 13.0003 6.58217 13.1863 7 13.5001V5.36788C7 4.9305 7.28425 4.54387 7.70173 4.4134L14.7017 2.2259ZM8 7.32019L15 5.13269V3.18038L8 5.36788V7.32019ZM5.5 14.0003C4.67157 14.0003 4 14.6719 4 15.5003C4 16.3287 4.67157 17.0003 5.5 17.0003C6.32843 17.0003 7 16.3287 7 15.5003C7 14.6719 6.32843 14.0003 5.5 14.0003ZM12 13.5003C12 14.3287 12.6716 15.0003 13.5 15.0003C14.3284 15.0003 15 14.3287 15 13.5003C15 12.6719 14.3284 12.0003 13.5 12.0003C12.6716 12.0003 12 12.6719 12 13.5003Z\"/></svg>","pause":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M5 2C3.89543 2 3 2.89543 3 4V16C3 17.1046 3.89543 18 5 18H7C8.10457 18 9 17.1046 9 16V4C9 2.89543 8.10457 2 7 2H5ZM4 4C4 3.44772 4.44772 3 5 3H7C7.55228 3 8 3.44772 8 4V16C8 16.5523 7.55228 17 7 17H5C4.44772 17 4 16.5523 4 16V4ZM13 2C11.8954 2 11 2.89543 11 4V16C11 17.1046 11.8954 18 13 18H15C16.1046 18 17 17.1046 17 16V4C17 2.89543 16.1046 2 15 2H13ZM12 4C12 3.44772 12.4477 3 13 3H15C15.5523 3 16 3.44772 16 4V16C16 16.5523 15.5523 17 15 17H13C12.4477 17 12 16.5523 12 16V4Z\"/></svg>","phone":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M6.5 2C5.67157 2 5 2.67157 5 3.5V16.5C5 17.3284 5.67157 18 6.5 18H13.5C14.3284 18 15 17.3284 15 16.5V3.5C15 2.67157 14.3284 2 13.5 2H6.5ZM6 3.5C6 3.22386 6.22386 3 6.5 3H13.5C13.7761 3 14 3.22386 14 3.5V16.5C14 16.7761 13.7761 17 13.5 17H6.5C6.22386 17 6 16.7761 6 16.5V3.5ZM8.5 14C8.22386 14 8 14.2239 8 14.5C8 14.7761 8.22386 15 8.5 15H11.5C11.7761 15 12 14.7761 12 14.5C12 14.2239 11.7761 14 11.5 14H8.5Z\"/></svg>","play":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M17.2204 8.68703C18.2558 9.25661 18.2558 10.7434 17.2204 11.313L7.2234 16.812C6.22371 17.362 5 16.6393 5 15.4991L5 4.50093C5 3.36068 6.22371 2.63805 7.2234 3.18795L17.2204 8.68703ZM16.7381 10.4377C17.0833 10.2478 17.0833 9.7522 16.7381 9.56234L6.74113 4.06327C6.4079 3.87997 6 4.12084 6 4.50093L6 15.4991C6 15.8792 6.4079 16.12 6.74114 15.9367L16.7381 10.4377Z\"/></svg>","share_android":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M14.5 2.5C13.1193 2.5 12 3.61929 12 5C12 5.20996 12.0259 5.41391 12.0747 5.60883L7.48477 8.15881C7.02685 7.74957 6.42235 7.5 5.75 7.5C4.23122 7.5 3 8.61929 3 10C3 11.3807 4.23122 12.5 5.75 12.5C6.42235 12.5 7.02685 12.2504 7.48477 11.8412L12.0747 14.3912C12.0259 14.5861 12 14.79 12 15C12 16.3807 13.1193 17.5 14.5 17.5C15.8807 17.5 17 16.3807 17 15C17 13.6193 15.8807 12.5 14.5 12.5C13.7819 12.5 13.1342 12.8027 12.6787 13.2877L8.11809 10.754C8.20434 10.5174 8.25 10.2636 8.25 10C8.25 9.73638 8.20434 9.48257 8.11809 9.24599L12.6787 6.7123C13.1342 7.19732 13.7819 7.5 14.5 7.5C15.8807 7.5 17 6.38071 17 5C17 3.61929 15.8807 2.5 14.5 2.5ZM13 5C13 4.17157 13.6716 3.5 14.5 3.5C15.3284 3.5 16 4.17157 16 5C16 5.82843 15.3284 6.5 14.5 6.5C13.6716 6.5 13 5.82843 13 5ZM5.75 8.5C4.7835 8.5 4 9.17157 4 10C4 10.8284 4.7835 11.5 5.75 11.5C6.7165 11.5 7.5 10.8284 7.5 10C7.5 9.17157 6.7165 8.5 5.75 8.5ZM13 15C13 14.1716 13.6716 13.5 14.5 13.5C15.3284 13.5 16 14.1716 16 15C16 15.8284 15.3284 16.5 14.5 16.5C13.6716 16.5 13 15.8284 13 15Z\" fill-rule=\"evenodd\"/></svg>","video":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M5 4C3.34315 4 2 5.34315 2 7V13C2 14.6569 3.34315 16 5 16H10C11.6569 16 13 14.6569 13 13V12.6787L16.0372 14.7759C16.8664 15.3484 17.9975 14.7549 17.9975 13.7473V6.25215C17.9975 5.24453 16.8664 4.65101 16.0372 5.22353L13 7.32067V7C13 5.34315 11.6569 4 10 4H5ZM13 8.53588L16.6054 6.04643C16.7712 5.93193 16.9975 6.05063 16.9975 6.25215V13.7473C16.9975 13.9488 16.7712 14.0675 16.6054 13.953L13 11.4635V8.53588ZM3 7C3 5.89543 3.89543 5 5 5H10C11.1046 5 12 5.89543 12 7V13C12 14.1046 11.1046 15 10 15H5C3.89543 15 3 14.1046 3 13V7Z\"/></svg>","warning":"<svg viewBox=\"0 0 20 20\" fill=\"currentColor\" aria-hidden=\"true\" class=\"zcl-ico\"><path d=\"M7.37013 3.55566C8.50949 1.48158 11.4895 1.48168 12.629 3.55566L18.1251 13.5605C19.2227 15.5597 17.7759 18.0046 15.4952 18.0049H4.5039C2.22288 18.0048 0.776902 15.5598 1.87498 13.5605L7.37013 3.55566ZM11.753 4.03711C10.9934 2.65441 9.00677 2.65456 8.24709 4.03711L2.75096 14.042C2.01908 15.3748 2.98329 17.0048 4.5039 17.0049H15.4952C17.0156 17.0046 17.9798 15.3747 17.2481 14.042L11.753 4.03711ZM10 12.75C10.4142 12.7501 10.75 13.0858 10.75 13.5C10.75 13.9141 10.4141 14.2499 10 14.25C9.58587 14.25 9.2501 13.9141 9.25003 13.5C9.25003 13.0858 9.58582 12.75 10 12.75ZM10 6.5C10.2761 6.50007 10.5 6.7239 10.5 7V11C10.5 11.276 10.2761 11.4999 10 11.5C9.72394 11.5 9.50011 11.2761 9.50003 11V7C9.50003 6.72386 9.72389 6.5 10 6.5Z\"/></svg>"};
  const ICO_CAMERA = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>';
  const ICO_CLIP = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="2" width="8" height="4" rx="1" ry="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/></svg>';
  const ICO_ADD = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14"/></svg>';
  const ICO_EDIT = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"></path><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"></path></svg>';

  const L = {
    vi: {
      devicesSec: 'Thiết bị ({n})',
      noPeers: 'Chưa có thiết bị trình duyệt khác',
      save: 'Lưu',
      cancel: 'Hủy',
      renameTip: 'Đổi tên máy',
      pendingBadge: 'Chờ',
      statusOnline: 'Trực tuyến',
      statusOffline: 'Đã ngắt kết nối',
      reconnecting: 'Đang nối lại...',
      pairDesc: 'Ghép đôi để nhắn tin và gửi file trực tiếp.',
      pairBtn: 'Ghép đôi',
      waitingCode: 'Chờ {name} xác nhận mã ghép đôi:',
      incomingPair: '{name} muốn ghép đôi. Đối chiếu mã:',
      accept: 'Chấp nhận',
      reject: 'Từ chối',
      unpair: 'Hủy ghép đôi',
      confirmUnpair: 'Hủy ghép đôi với {name}?',
      attachTip: 'Chọn file để gửi',
      groupTip: 'Gửi file cho tất cả máy đã ghép đôi',
      folderTip: 'Chọn thư mục để gửi',
      cameraTip: 'Chụp ảnh gửi ngay',
      msgPh: 'Nhập tin nhắn...',
      sendMsg: 'Gửi',
      waitRecv: 'Đang chờ người nhận tải về',
      waitSender: 'Đang tải lên...',
      readyDl: 'Sẵn sàng tải về',
      dlBtn: 'Tải về',
      dlAll: 'Tải tất cả (.zip)',
      dlSelectedZip: 'Tải {n} mục (.zip)',
      filterPh: 'Lọc tệp...',
      downloadedTag: 'Đã tải',
      reconnectBtn: 'Thử nối lại ngay',
      pauseBtn: 'Tạm dừng',
      resumeBtn: 'Tiếp tục',
      pauseAll: 'Tạm dừng tất cả',
      resumeAll: 'Tiếp tục tất cả',
      globalSending: 'Đang gửi {n} tệp · {pct}%',
      globalPaused: 'Đã tạm dừng {n} tệp · {pct}%',
      sharedCount: '{n} file đang chia sẻ',
      sending: 'Đang gửi {p}%',
      sendingBatch: 'Đang gửi {done}/{total} file · {pct}%',
      sentBatch: 'Đã gửi {total} file · {size}',
      batchHasErrors: '{done}/{total} file hoàn tất · {err} chưa gửi được',
      showList: 'Xem danh sách ({n})',
      hideList: 'Thu gọn',
      cancelAll: 'Hủy tất cả',
      retryFailed: 'Thử lại ({n})',
      done: 'Đã gửi',
      doneRecv: 'Đã tải',
      err: 'Chưa gửi được',
      errDenied: 'Thiết bị chưa ghép đôi',
      errBusy: 'Máy chủ đang bận, hãy thử lại sau vài giây',
      errLimit: 'Máy chủ đang bận, hãy thử gửi lại sau vài giây',
      errMsg: 'Không gửi được tin nhắn. Hãy thử lại.',
      emptyFeed: 'Thả file hoặc nhập tin nhắn bên dưới',
      emptyHostFeed: 'Thả file hoặc nhập tin nhắn bên dưới',
      emptyMobile: 'Chọn ảnh, file hoặc nhập tin nhắn bên dưới',
      emptyDropOnly: 'Phòng thu tệp riêng tư: chọn hoặc thả file để nộp tới chủ phòng (mỗi thiết bị vào thư mục riêng, không thấy file của người khác).',
      msgPhDropOnly: 'Nhập ghi chú gửi riêng tới chủ phòng...',
      treeTruncated: 'Thư mục có hơn 1.000 mục — đang hiển thị 1.000 mục đầu tiên. Hãy tải gói (.zip) để lấy toàn bộ.',
      zipLargeWarn: 'Tệp từ 4 GB trở lên không gộp vào gói .zip, vui lòng tải riêng từng tệp.',
      selectFileAria: 'Chọn tệp {name}',
      downloadPhotoTip: 'Tải ảnh này',
      downloadVideoTip: 'Tải video này',
      downloadAlbumTip: 'Tải nhóm ảnh (.zip)',
      pickFilesCta: 'Chọn ảnh hoặc file',
      takePhotoCta: 'Chụp ảnh',
      copy: 'Sao chép',
      copied: 'Đã chép',
      previewAlt: 'Xem trước ảnh',
      sessionWarn: 'Phiên sắp hết hạn sau {sec}s',
      extendBtn: 'Gia hạn +10 phút',
      browseBtn: 'Mở thư mục',
      previewBtn: 'Xem trước',
      readFileBtn: 'Đọc tệp',
      playVideoBtn: 'Phát video',
      docEmpty: 'Tài liệu trống.',
      docUnsupported: 'Không xem trước trực tiếp được định dạng tệp này. Hãy tải về để mở.',
      docTruncated: 'Chỉ hiển thị phần đầu của tệp lớn. Tải về để xem đầy đủ.',
      slideLabel: 'Trang chiếu {n}',
      reofferBtn: 'Xin gửi lại',
      reofferSent: 'Đã gửi yêu cầu gửi lại tới máy gửi',
      reofferNotice: '{name} muốn nhận lại file {file}',
      cancelPairBtn: 'Hủy yêu cầu',
      pairRejected: '{name} đã từ chối yêu cầu ghép đôi',
      pairExpired: 'Yêu cầu ghép đôi đã hết hạn',
      slowConnErr: 'Kết nối tải quá chậm, bấm Xin gửi lại để thử lại',
      groupProgress: 'Đã nhận {done}/{total} máy',
      dlOriginal: 'Tải về',
      closeBtn: 'Đóng',
      allPhotos: 'Tất cả ảnh',
      allPhotosCount: 'Tất cả ảnh ({n})',
      sharedFilesTitle: 'Đã chia sẻ {n} file',
      fileListTitle: 'Danh sách tệp ({n})',
      fileDetailTitle: 'Chi tiết tệp',
      fileDetailTip: 'Xem chi tiết tệp',
      andMoreFiles: 'và {n} mục khác',
      emptyFolder: 'Thư mục này không có file nào',
      loading: 'Đang tải...',
      chooseRecipientsTitle: 'Chọn máy nhận file',
      sendSelectedBtn: 'Gửi tới máy đã chọn',
      addMoreFilesTip: 'Thêm ảnh hoặc file vào lượt gửi',
      removeStagedTip: 'Bỏ khỏi lượt gửi',
      pasteClipTip: 'Dán ảnh hoặc chữ từ clipboard',
      pasteClipHint: 'Nhấn Ctrl+V để dán ảnh hoặc file từ clipboard.',
      pasteClipEmpty: 'Bộ nhớ tạm hiện đang trống.',
      todayAt: 'Hôm nay {time}',
      yesterdayAt: 'Hôm qua {time}',
      fullTimeFmt: '{time} · {d} Tháng {m}, {y}',
    },
    en: {
      devicesSec: 'Devices ({n})',
      noPeers: 'No other browser devices yet',
      save: 'Save',
      cancel: 'Cancel',
      renameTip: 'Rename device',
      pendingBadge: 'Pending',
      statusOnline: 'Online',
      statusOffline: 'Disconnected',
      reconnecting: 'Reconnecting...',
      pairDesc: 'Pair to exchange messages and files directly.',
      pairBtn: 'Pair',
      waitingCode: 'Waiting for {name} to confirm code:',
      incomingPair: '{name} wants to pair. Confirm matching code:',
      accept: 'Accept',
      reject: 'Decline',
      unpair: 'Unpair',
      confirmUnpair: 'Unpair {name}?',
      attachTip: 'Choose files to send',
      groupTip: 'Send files to all paired devices',
      folderTip: 'Choose folder to send',
      cameraTip: 'Take photo & send',
      msgPh: 'Type a message...',
      sendMsg: 'Send',
      waitRecv: 'Waiting for receiver to download',
      waitSender: 'Uploading...',
      readyDl: 'Ready to download',
      dlBtn: 'Download',
      dlAll: 'Download All (.zip)',
      dlSelectedZip: 'Download {n} (.zip)',
      filterPh: 'Filter files...',
      downloadedTag: 'Downloaded',
      reconnectBtn: 'Reconnect now',
      pauseBtn: 'Pause',
      resumeBtn: 'Resume',
      pauseAll: 'Pause all',
      resumeAll: 'Resume all',
      globalSending: 'Sending {n} files · {pct}%',
      globalPaused: 'Paused {n} files · {pct}%',
      sharedCount: '{n} shared files',
      sending: 'Sending {p}%',
      sendingBatch: 'Sending {done}/{total} files · {pct}%',
      sentBatch: 'Sent {total} files · {size}',
      batchHasErrors: '{done}/{total} files done · {err} failed',
      showList: 'Show list ({n})',
      hideList: 'Collapse',
      cancelAll: 'Cancel all',
      retryFailed: 'Retry ({n})',
      done: 'Sent',
      doneRecv: 'Downloaded',
      err: 'Failed',
      errDenied: 'Devices are not paired',
      errBusy: 'Host is busy, try again in a few seconds',
      errLimit: 'Host is busy, try again in a few seconds',
      errMsg: 'Could not send message. Please try again.',
      emptyFeed: 'Drop files or type a message below',
      emptyHostFeed: 'Drop files or type a message below',
      emptyMobile: 'Choose photos, files, or type a message below',
      emptyDropOnly: 'Private drop room: drop or pick files to submit to the host (saved in a folder named after your device; other guests stay hidden).',
      msgPhDropOnly: 'Send a private note to the host...',
      treeTruncated: 'This folder has more than 1,000 files — showing the first 1,000. Download (.zip) to get everything.',
      zipLargeWarn: 'Files 4 GB or larger are skipped in .zip — download them individually.',
      selectFileAria: 'Select file {name}',
      downloadPhotoTip: 'Download photo',
      downloadVideoTip: 'Download video',
      downloadAlbumTip: 'Download photos (.zip)',
      pickFilesCta: 'Choose photos or files',
      takePhotoCta: 'Take photo',
      copy: 'Copy',
      copied: 'Copied',
      previewAlt: 'Image preview',
      sessionWarn: 'Session expires in {sec}s',
      extendBtn: 'Extend +10 min',
      browseBtn: 'Browse',
      previewBtn: 'Preview',
      readFileBtn: 'Read file',
      playVideoBtn: 'Play video',
      docEmpty: 'Document is empty.',
      docUnsupported: 'Cannot preview this file type inline. Download it to open.',
      docTruncated: 'Showing the beginning of a large file. Download to view in full.',
      slideLabel: 'Slide {n}',
      reofferBtn: 'Request resend',
      reofferSent: 'Resend request sent to sender',
      reofferNotice: '{name} requested {file} again',
      cancelPairBtn: 'Cancel request',
      pairRejected: '{name} declined the pairing request',
      pairExpired: 'Pairing request expired',
      slowConnErr: 'Download was too slow — tap Request resend',
      groupProgress: '{done}/{total} devices received',
      dlOriginal: 'Download',
      closeBtn: 'Close',
      allPhotos: 'All photos',
      allPhotosCount: 'All photos ({n})',
      sharedFilesTitle: 'Shared {n} files',
      fileListTitle: 'File list ({n})',
      fileDetailTitle: 'File details',
      fileDetailTip: 'View file details',
      andMoreFiles: 'and {n} more',
      emptyFolder: 'This folder has no files',
      loading: 'Loading...',
      chooseRecipientsTitle: 'Choose recipients',
      sendSelectedBtn: 'Send to selected',
      addMoreFilesTip: 'Add more photos or files',
      removeStagedTip: 'Remove from batch',
      pasteClipTip: 'Paste photo or text from clipboard',
      pasteClipHint: 'Press Ctrl+V to paste photos or files from clipboard.',
      pasteClipEmpty: 'Clipboard is currently empty.',
      todayAt: 'Today {time}',
      yesterdayAt: 'Yesterday {time}',
      fullTimeFmt: '{time} · {d}/{m}/{y}',
    }
  };

  function tr(){ const g = window.ZclGuest; return L[(g && g.getLang && g.getLang()) || 'vi'] || L.vi; }
  function tok(){ const g = window.ZclGuest; return (g && g.getToken && g.getToken()) || ''; }
  function fmtB(n){ const g = window.ZclGuest; return (g && g.formatBytes) ? g.formatBytes(n) : (n + ' B'); }
  function sfx(k){ const g = window.ZclGuest; if (g && g.playSfx) g.playSfx(k); }
  function fmtCode(c){ return (c && c.length === 6) ? (c.slice(0, 3) + ' ' + c.slice(3)) : (c || ''); }
  function isTouchLike(){ return !(window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches); }

  function deviceIcon(name){
    const s = String(name || '');
    if (/iPhone|iPad|Android|Phone|Mobile|Pixel|Galaxy/i.test(s)) return ICO.phone;
    if (/Laptop|MacBook|Surface|ThinkPad|ZenBook|IdeaPad|XPS/i.test(s)) return ICO.laptop;
    return ICO.desktop;
  }

  function _docBadgeSvg(tag){
    const fs = tag.length === 1 ? '8.5' : '5.2';
    return '<svg class="zcl-ico" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
      + '<path d="M5 2.5h6.5L15.5 6.5V16a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 16V4A1.5 1.5 0 0 1 5 2.5Z"/>'
      + '<path d="M11.5 2.5V6.5h4"/>'
      + '<text x="9.5" y="14.2" text-anchor="middle" fill="currentColor" stroke="none" font-size="' + fs + '" font-weight="700" font-family="system-ui,-apple-system,sans-serif">' + tag + '</text>'
      + '</svg>';
  }

  const PLAY_TRI_SVG = '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4.2 2.8a.9.9 0 0 1 1.36-.77l8.2 5.2a.9.9 0 0 1 0 1.54l-8.2 5.2A.9.9 0 0 1 4.2 13.2V2.8Z"/></svg>';

  function isVideoName(name){
    return /\.(mp4|mov|mkv|webm|avi|m4v|wmv|flv|3gp|mpg|mpeg|ts)$/i.test(String(name || ''));
  }

  function fileIcon(isDir, name){
    if (isDir) return ICO.folder;
    const n = String(name || '').toLowerCase();
    if (/\.(png|jpe?g|webp|gif|bmp|svg|heic|ico|avif)$/.test(n)) return ICO.image;
    if (isVideoName(n)) return ICO.video;
    if (/\.(mp3|wav|flac|aac|ogg|m4a|opus|wma)$/.test(n)) return ICO.music_note_2;
    if (/\.pdf$/.test(n)) return _docBadgeSvg('PDF');
    if (/\.(docx?|rtf|odt)$/.test(n)) return _docBadgeSvg('W');
    if (/\.(xlsx?|xlsm|ods|csv|tsv)$/.test(n)) return _docBadgeSvg('X');
    if (/\.(pptx?|odp)$/.test(n)) return _docBadgeSvg('P');
    if (/\.(zip|rar|7z|tar|gz|tgz|xz)$/.test(n)) return ICO.folder_zip;
    if (/\.(txt|md|markdown|log)$/.test(n)) return _docBadgeSvg('TXT');
    if (/\.(json|xml|ya?ml|toml|ini|cfg|py|js|mjs|ts|tsx|jsx|java|kt|c|h|cpp|cs|go|rs|php|html?|css|scss|sql|sh|bat|ps1)$/.test(n)) return _docBadgeSvg('&lt;/&gt;');
    return ICO.document;
  }

  async function openDocPreviewModal(fileId, filename, dlUrl, isPdf){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubDocPreviewModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const back = document.createElement('div');
    back.id = 'hubDocPreviewModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-doc-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubDocTitle');

    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const title = document.createElement('span');
    title.id = 'hubDocTitle';
    title.style.overflow = 'hidden';
    title.style.textOverflow = 'ellipsis';
    title.style.whiteSpace = 'nowrap';
    title.innerText = filename || '';
    const headActs = document.createElement('div');
    headActs.style.display = 'flex';
    headActs.style.gap = '6px';
    headActs.style.flexShrink = '0';

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.className = 'btn-mini hidden';
    copyBtn.innerText = t.copy;

    const dlA = document.createElement('a');
    dlA.className = 'btn-mini';
    dlA.href = dlUrl;
    dlA.setAttribute('download', filename || 'file');
    dlA.innerText = t.dlOriginal;

    const closeModal = () => {
      if (ac) { try { ac.abort(); } catch (_) {} }
      document.removeEventListener('keydown', onEsc);
      back.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    back._cleanup = closeModal;
    const onEsc = (e) => { if (e.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onEsc);

    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'btn-mini';
    cls.innerText = t.closeBtn;
    cls.onclick = closeModal;
    headActs.append(copyBtn, dlA, cls);
    head.append(title, headActs);

    const body = document.createElement('div');
    body.className = 'hub-doc-body';
    box.append(head, body);
    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();

    if (isPdf) {
      const iframe = document.createElement('iframe');
      iframe.className = 'hub-doc-frame';
      iframe.title = filename || 'PDF';
      iframe.src = '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
      body.appendChild(iframe);
      return;
    }

    body.innerText = t.loading;
    try {
      const r = await fetch('/api/preview/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()), ac ? { signal: ac.signal } : undefined);
      if (!back.isConnected) return;
      const d = r.ok ? await r.json() : null;
      if (!back.isConnected) return;
      body.innerHTML = '';
      if (!d || d.kind === 'unsupported') {
        body.innerText = t.docUnsupported;
        return;
      }
      let copyText = '';
      if (d.kind === 'text' || d.kind === 'code') {
        const pre = document.createElement('pre');
        pre.className = 'hub-doc-pre';
        pre.textContent = d.text || '';
        body.appendChild(pre);
        copyText = d.text || '';
      } else if (d.kind === 'document') {
        const prose = document.createElement('div');
        prose.className = 'hub-doc-prose';
        const blocks = Array.isArray(d.blocks) ? d.blocks : [];
        const chunks = [];
        if (!blocks.length) {
          prose.textContent = t.docEmpty;
        }
        blocks.forEach((b) => {
          if (b.kind === 'heading') {
            const h = document.createElement('h3');
            h.textContent = b.text || '';
            prose.appendChild(h);
            chunks.push(b.text || '');
          } else if (b.kind === 'paragraph') {
            const p = document.createElement('p');
            p.textContent = b.text || '';
            prose.appendChild(p);
            chunks.push(b.text || '');
          } else if (b.kind === 'table' && Array.isArray(b.rows)) {
            const tw = document.createElement('div');
            tw.className = 'hub-doc-table-wrap';
            const tb = document.createElement('table');
            tb.className = 'hub-doc-table';
            b.rows.forEach((row) => {
              const trEl = document.createElement('tr');
              (row || []).forEach((cell) => {
                const td = document.createElement('td');
                td.textContent = String(cell || '');
                trEl.appendChild(td);
              });
              tb.appendChild(trEl);
              chunks.push((row || []).join('\t'));
            });
            tw.appendChild(tb);
            prose.appendChild(tw);
          }
        });
        body.appendChild(prose);
        copyText = chunks.join('\n\n');
      } else if (d.kind === 'table') {
        const sheets = Array.isArray(d.sheets) ? d.sheets : [];
        if (!sheets.length) {
          body.textContent = t.docEmpty;
        } else {
          const tableHost = document.createElement('div');
          const renderSheet = (sh) => {
            tableHost.innerHTML = '';
            const tw = document.createElement('div');
            tw.className = 'hub-doc-table-wrap';
            const tb = document.createElement('table');
            tb.className = 'hub-doc-table';
            (sh.rows || []).forEach((row) => {
              const trEl = document.createElement('tr');
              (row || []).forEach((cell) => {
                const td = document.createElement('td');
                td.textContent = String(cell || '');
                trEl.appendChild(td);
              });
              tb.appendChild(trEl);
            });
            tw.appendChild(tb);
            tableHost.appendChild(tw);
          };
          if (sheets.length > 1) {
            const tabs = document.createElement('div');
            tabs.className = 'hub-doc-tabs';
            sheets.forEach((sh, i) => {
              const b = document.createElement('button');
              b.type = 'button';
              b.className = 'hub-doc-tab' + (i === 0 ? ' active' : '');
              b.textContent = sh.name || ('Sheet ' + (i + 1));
              b.onclick = () => {
                tabs.querySelectorAll('.hub-doc-tab').forEach((x) => x.classList.remove('active'));
                b.classList.add('active');
                renderSheet(sh);
              };
              tabs.appendChild(b);
            });
            body.appendChild(tabs);
          }
          body.appendChild(tableHost);
          renderSheet(sheets[0]);
        }
      } else if (d.kind === 'slides') {
        const slides = Array.isArray(d.slides) ? d.slides : [];
        const chunks = [];
        slides.forEach((sl) => {
          const card = document.createElement('div');
          card.className = 'hub-doc-slide';
          const num = document.createElement('div');
          num.className = 'hub-doc-slide-num';
          const hdr = t.slideLabel.replace('{n}', String(sl.index || ''));
          num.textContent = hdr;
          card.appendChild(num);
          const lines = Array.isArray(sl.lines) ? sl.lines : [];
          lines.forEach((ln) => {
            const p = document.createElement('p');
            p.style.margin = '4px 0';
            p.textContent = ln;
            card.appendChild(p);
          });
          body.appendChild(card);
          chunks.push([hdr, ...lines].join('\n'));
        });
        copyText = chunks.join('\n\n');
      }
      if (copyText) {
        copyBtn.classList.remove('hidden');
        copyBtn.onclick = () => {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(copyText).then(() => { copyBtn.innerText = t.copied; }).catch(() => {});
          }
        };
      }
      if (d.truncated) {
        const note = document.createElement('div');
        note.className = 'hub-doc-note';
        note.innerText = t.docTruncated;
        box.appendChild(note);
      }
    } catch (_) {
      body.innerText = t.err;
    }
  }

  const st = {
    sessionId: '',
    hubEnabled: true,
    myId: '',
    myName: '',
    hostName: 'ZCL Teleport',
    peers: [],
    selected: 'host',
    renderedPeer: '',
    renderedPaired: null,
    renderedHostScope: null,
    _hostFeedSig: '',
    _lastHostCountKey: '',
    _hostOrder: {},
    _hostTs: {},
    _hostSeq: 0,
    expandedBatches: {},
    thumbUrls: {},
    stagedFiles: {},
    stageSeq: 0,
    editingName: false,
    confirmUnpairId: '',
    composerError: '',
    feeds: {},
    _peerFeedSig: {},
    relays: {},
    unread: {},
    flashUntil: {},
    _flashTimers: {},
    expiresAt: null,
    sessionWarnSec: 0,
    _sessionTick: null,
    downloadedIds: (() => { try { return JSON.parse(sessionStorage.getItem('zcl_dl_ids') || '{}') || {}; } catch (_) { return {}; } })(),
    selectedFileIds: {},
    fileFilter: '',
  };

  function markFileDownloaded(fid){
    if (!fid) return;
    st.downloadedIds[fid] = 1;
    try { sessionStorage.setItem('zcl_dl_ids', JSON.stringify(st.downloadedIds)); } catch (_) {}
    st._hostFeedSig = '';
    const g = window.ZclGuest;
    if (g && g.getHostState && st.selected === 'host') renderHostFeed(g.getHostState());
  }

  function getActiveRelayCount(){
    return Object.values(st.relays).filter((r) => r && (r.status === 'uploading' || (r.mode === 'stream' && r.status === 'waiting'))).length;
  }

  function _feedStorageKey(){ return 'zcl_hub_feeds_' + (st.sessionId || tok() || 'default'); }
  function saveFeedsToSession(){
    try {
      const compact = {};
      Object.keys(st.feeds).forEach((pid) => {
        const list = (st.feeds[pid] || []).filter((x) => x.kind === 'text').slice(-100);
        if (list.length) compact[pid] = list;
      });
      sessionStorage.setItem(_feedStorageKey(), JSON.stringify(compact));
    } catch (_) {}
  }
  function loadFeedsFromSession(){
    try {
      const raw = sessionStorage.getItem(_feedStorageKey());
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object') {
        Object.keys(parsed).forEach((pid) => {
          if (Array.isArray(parsed[pid]) && !st.feeds[pid]) st.feeds[pid] = parsed[pid];
        });
      }
    } catch (_) {}
  }
  loadFeedsFromSession();

  function openGalleryLightbox(items, startIdx, opts){
    if (!Array.isArray(items) || !items.length) return;
    const options = opts || {};
    let idx = Math.max(0, Math.min(startIdx || 0, items.length - 1));
    let gridMode = !!(options.startInGrid && items.length >= 2);
    let zoomed = false;
    let lastTap = 0;
    let touchX = null;
    const t = tr();
    const old = document.getElementById('hubGalleryLightbox');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const wrap = document.createElement('div');
    wrap.id = 'hubGalleryLightbox';
    wrap.className = 'hub-gal-backdrop';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-labelledby', 'hubGalTitle');
    const prevFocus = document.activeElement;

    const head = document.createElement('div');
    head.className = 'hub-gal-head';
    const headTitle = document.createElement('span');
    headTitle.id = 'hubGalTitle';
    headTitle.className = 'hub-gal-cap';
    const headActs = document.createElement('div');
    headActs.className = 'hub-gal-head-acts';
    const gridToggleBtn = document.createElement('button');
    gridToggleBtn.type = 'button';
    gridToggleBtn.className = 'btn-mini';
    gridToggleBtn.innerText = t.allPhotos;
    const zipA = document.createElement('a');
    zipA.className = 'btn-mini';
    zipA.innerText = t.dlAll;
    if (options.zipUrl) {
      zipA.href = options.zipUrl;
      zipA.setAttribute('download', options.zipName || 'teleport-photos.zip');
    }
    const closeB = document.createElement('button');
    closeB.type = 'button';
    closeB.className = 'btn-mini';
    closeB.innerText = t.closeBtn;
    headActs.append(gridToggleBtn, zipA, closeB);
    head.append(headTitle, headActs);

    const gridWrap = document.createElement('div');
    gridWrap.className = 'hub-gal-grid-wrap';
    const gridEl = document.createElement('div');
    gridEl.className = 'hub-gal-grid';
    items.forEach((it, i) => {
      const tile = document.createElement('button');
      tile.type = 'button';
      tile.className = 'hub-gal-tile';
      tile.title = it.name || '';
      tile.setAttribute('aria-label', it.name || t.previewAlt);
      if (it.isVideo || isVideoName(it.name)) {
        const v = document.createElement('video');
        v.src = it.url + '#t=0.1';
        v.muted = true;
        v.playsInline = true;
        v.preload = 'metadata';
        tile.appendChild(v);
        const playOv = document.createElement('span');
        playOv.className = 'hub-video-play-badge compact';
        playOv.innerHTML = PLAY_TRI_SVG;
        tile.appendChild(playOv);
      } else {
        const im = document.createElement('img');
        im.src = it.url;
        im.alt = it.name || t.previewAlt;
        im.loading = 'lazy';
        tile.appendChild(im);
      }
      tile.onclick = (e) => {
        e.stopPropagation();
        idx = i;
        gridMode = false;
        syncMode();
      };
      gridEl.appendChild(tile);
    });
    gridWrap.appendChild(gridEl);

    const stage = document.createElement('div');
    stage.className = 'hub-gal-stage';
    const prevBtn = document.createElement('button');
    prevBtn.type = 'button';
    prevBtn.className = 'hub-gal-nav prev';
    prevBtn.setAttribute('aria-label', '‹');
    prevBtn.innerText = '‹';
    const nextBtn = document.createElement('button');
    nextBtn.type = 'button';
    nextBtn.className = 'hub-gal-nav next';
    nextBtn.setAttribute('aria-label', '›');
    nextBtn.innerText = '›';
    const bar = document.createElement('div');
    bar.className = 'hub-gal-bar';
    const cap = document.createElement('span');
    cap.id = 'hubGalCap';
    cap.className = 'hub-gal-cap';
    const dlA = document.createElement('a');
    dlA.className = 'btn-mini';
    dlA.innerText = t.dlOriginal;
    const stopMedia = () => {
      stage.querySelectorAll('video,audio').forEach((m) => {
        try { m.pause(); m.removeAttribute('src'); m.load(); } catch (_) {}
      });
    };
    const close = () => {
      stopMedia();
      document.removeEventListener('keydown', onKey);
      wrap.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    wrap._cleanup = close;
    closeB.onclick = close;
    wrap.onclick = (e) => { if (e.target === wrap || e.target === stage) close(); };
    const renderItem = () => {
      zoomed = false;
      stage.querySelectorAll('img,video,audio').forEach((n) => n.remove());
      const cur = items[idx];
      const mime = String(cur.mime || '').toLowerCase();
      if (cur.isVideo || mime.startsWith('video/') || isVideoName(cur.name) || /\.(mp4|webm|mov|mkv)(\?|$)/i.test(cur.url)) {
        const v = document.createElement('video');
        v.src = cur.url;
        v.controls = true;
        v.autoplay = true;
        v.playsInline = true;
        stage.insertBefore(v, prevBtn);
      } else if (mime.startsWith('audio/') || /\.(mp3|ogg|wav|m4a|aac)(\?|$)/i.test(cur.url)) {
        const a = document.createElement('audio');
        a.src = cur.url;
        a.controls = true;
        stage.insertBefore(a, prevBtn);
      } else {
        const img = document.createElement('img');
        img.src = cur.url;
        img.alt = cur.name || '';
        img.onclick = (e) => {
          e.stopPropagation();
          const now = Date.now();
          if (now - lastTap < 350) { zoomed = !zoomed; img.style.transform = zoomed ? 'scale(1.85)' : ''; }
          lastTap = now;
        };
        img.ondblclick = (e) => { e.stopPropagation(); zoomed = !zoomed; img.style.transform = zoomed ? 'scale(1.85)' : ''; };
        stage.insertBefore(img, prevBtn);
      }
      prevBtn.classList.toggle('hidden', items.length < 2);
      nextBtn.classList.toggle('hidden', items.length < 2);
      const posTxt = items.length > 1 ? ((idx + 1) + '/' + items.length + ' · ') : '';
      cap.innerText = posTxt + (cur.name || '');
      headTitle.innerText = items.length > 1 ? ((idx + 1) + ' / ' + items.length) : (cur.name || '');
      dlA.href = cur.dlUrl || cur.url.replace('&inline=1', '');
      dlA.setAttribute('download', cur.name || 'file');
    };
    const syncMode = () => {
      const canGrid = items.length >= 2;
      if (!canGrid) gridMode = false;
      gridWrap.classList.toggle('hidden', !gridMode);
      stage.classList.toggle('hidden', gridMode);
      bar.classList.toggle('hidden', gridMode);
      gridToggleBtn.classList.toggle('hidden', !canGrid || gridMode);
      zipA.classList.toggle('hidden', !gridMode || !options.zipUrl);
      if (gridMode) {
        stopMedia();
        stage.querySelectorAll('img,video,audio').forEach((n) => n.remove());
        headTitle.innerText = t.allPhotosCount.replace('{n}', String(items.length));
      } else {
        renderItem();
      }
    };
    gridToggleBtn.onclick = (e) => {
      e.stopPropagation();
      gridMode = true;
      syncMode();
    };
    const step = (d) => { idx = (idx + d + items.length) % items.length; renderItem(); };
    prevBtn.onclick = (e) => { e.stopPropagation(); step(-1); };
    nextBtn.onclick = (e) => { e.stopPropagation(); step(1); };
    stage.addEventListener('touchstart', (e) => { if (e.touches && e.touches.length === 1) touchX = e.touches[0].clientX; }, { passive: true });
    stage.addEventListener('touchend', (e) => {
      if (touchX === null || !e.changedTouches || !e.changedTouches.length) return;
      const dx = e.changedTouches[0].clientX - touchX;
      touchX = null;
      if (!gridMode && items.length > 1 && Math.abs(dx) > 45) step(dx < 0 ? 1 : -1);
    }, { passive: true });
    const onKey = (e) => {
      if (e.key === 'Escape') {
        if (!gridMode && options.startInGrid && items.length >= 2) {
          gridMode = true;
          syncMode();
        } else {
          close();
        }
      } else if (!gridMode && items.length > 1 && e.key === 'ArrowLeft') step(-1);
      else if (!gridMode && items.length > 1 && e.key === 'ArrowRight') step(1);
    };
    document.addEventListener('keydown', onKey);
    stage.append(prevBtn, nextBtn);
    bar.append(cap, dlA);
    wrap.append(head, gridWrap, stage, bar);
    document.body.appendChild(wrap);
    syncMode();
    closeB.focus();
  }

  function openBatchFilesModal(opts){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubBatchFilesModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const back = document.createElement('div');
    back.id = 'hubBatchFilesModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubBatchTitle');
    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const titleWrap = document.createElement('div');
    titleWrap.style.minWidth = '0';
    const title = document.createElement('div');
    title.id = 'hubBatchTitle';
    title.innerText = opts.title || t.fileListTitle.replace('{n}', String((opts.rows || []).length));
    titleWrap.appendChild(title);
    if (opts.subtitle) {
      const sub = document.createElement('div');
      sub.className = 'hub-modal-meta';
      sub.innerText = opts.subtitle;
      titleWrap.appendChild(sub);
    }
    const closeModal = () => {
      document.removeEventListener('keydown', onEsc);
      back.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    back._cleanup = closeModal;
    const onEsc = (e) => { if (e.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onEsc);
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'btn-mini';
    cls.innerText = t.closeBtn;
    cls.onclick = closeModal;
    head.append(titleWrap, cls);

    const body = document.createElement('div');
    body.className = 'hub-modal-body';
    (opts.rows || []).forEach((r) => {
      const row = document.createElement('div');
      row.className = 'hub-modal-row';
      const thumb = document.createElement(r.onPreview ? 'button' : 'div');
      if (r.onPreview) {
        thumb.type = 'button';
        thumb.onclick = () => { closeModal(); r.onPreview(); };
        thumb.title = t.previewBtn;
      }
      thumb.className = 'hub-modal-thumb';
      if (r.thumbUrl) {
        const im = document.createElement('img');
        im.src = r.thumbUrl;
        im.alt = r.name || '';
        im.loading = 'lazy';
        thumb.appendChild(im);
      } else {
        thumb.innerHTML = fileIcon(!!r.isDir, r.name || '');
      }
      const info = document.createElement('div');
      info.className = 'hub-modal-info';
      const nm = document.createElement('div');
      nm.className = 'hub-modal-name';
      nm.innerText = r.name || '';
      nm.title = r.name || '';
      const mt = document.createElement('div');
      mt.className = 'hub-modal-meta';
      mt.innerText = r.meta || '';
      info.append(nm, mt);
      const acts = document.createElement('div');
      acts.className = 'hub-modal-acts';
      (r.actions || []).forEach((a) => {
        acts.appendChild(buildSideCircleBtn({
          href: a.href,
          download: a.download,
          icon: a.icon,
          title: a.title,
          ariaLabel: a.ariaLabel || a.title,
          danger: !!a.danger,
          onClick: a.onClick ? () => { if (a.closeOnClick) closeModal(); a.onClick(); } : undefined,
        }));
      });
      row.append(thumb, info, acts);
      body.appendChild(row);
    });
    box.append(head, body);

    if (opts.zipUrl) {
      const foot = document.createElement('div');
      foot.className = 'hub-modal-foot';
      const dlAllA = document.createElement('a');
      dlAllA.className = 'btn-mini';
      dlAllA.href = opts.zipUrl;
      dlAllA.setAttribute('download', opts.zipName || 'teleport-files.zip');
      dlAllA.innerText = t.dlAll;
      if (opts.onDownloadAll) dlAllA.onclick = opts.onDownloadAll;
      foot.appendChild(dlAllA);
      box.appendChild(foot);
    }

    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();
  }

  async function openFolderModal(fileId, folderName){
    const t = tr();
    const prevFocus = document.activeElement;
    const old = document.getElementById('hubFolderModal');
    if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const back = document.createElement('div');
    back.id = 'hubFolderModal';
    back.className = 'hub-modal-backdrop';
    const box = document.createElement('div');
    box.className = 'hub-modal';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'hubFolderTitle');
    const head = document.createElement('div');
    head.className = 'hub-modal-head';
    const title = document.createElement('span');
    title.id = 'hubFolderTitle';
    title.innerText = folderName;
    const closeModal = () => {
      if (ac) { try { ac.abort(); } catch (_) {} }
      document.removeEventListener('keydown', onEsc);
      back.remove();
      if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
    };
    back._cleanup = closeModal;
    const onEsc = (e) => { if (e.key === 'Escape') closeModal(); };
    document.addEventListener('keydown', onEsc);
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'btn-mini';
    cls.innerText = t.closeBtn;
    cls.onclick = closeModal;
    head.append(title, cls);
    const body = document.createElement('div');
    body.className = 'hub-modal-body';
    body.innerText = t.loading;
    box.append(head, body);
    back.appendChild(box);
    back.onclick = (e) => { if (e.target === back) closeModal(); };
    document.body.appendChild(back);
    cls.focus();
    try {
      const r = await fetch('/api/shared/' + encodeURIComponent(fileId) + '/tree?token=' + encodeURIComponent(tok()), ac ? { signal: ac.signal } : undefined);
      if (!back.isConnected) return;
      const d = r.ok ? await r.json() : null;
      if (!back.isConnected) return;
      body.innerHTML = '';
      if (d && d.truncated) {
        const warn = document.createElement('div');
        warn.className = 'hub-tree-warn';
        warn.setAttribute('role', 'status');
        warn.innerText = t.treeTruncated;
        body.appendChild(warn);
      }
      const files = (d && Array.isArray(d.files)) ? d.files : [];
      if (!files.length) { body.innerText = t.emptyFolder; return; }
      const gallery = files.filter((x) => x.is_image || x.is_media).map((x) => ({
        url: '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(x.rel_path) + '&inline=1',
        dlUrl: '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(x.rel_path),
        name: x.name,
        mime: x.mime || '',
      }));
      const listHost = document.createElement('div');
      listHost.style.display = 'flex';
      listHost.style.flexDirection = 'column';
      listHost.style.gap = '8px';
      const renderTreeRows = (q) => {
        listHost.innerHTML = '';
        const needle = (q || '').trim().toLowerCase();
        const shown = needle ? files.filter((x) => (x.rel_path || '').toLowerCase().includes(needle)) : files;
        shown.forEach((f) => {
          const row = document.createElement('div');
          row.className = 'hub-tree-row';
          const meta = document.createElement('div');
          meta.className = 'hub-tree-meta';
          const nm = document.createElement('div');
          nm.className = 'hub-tree-name';
          nm.title = f.rel_path;
          nm.innerText = f.rel_path;
          const sub = document.createElement('div');
          sub.className = 'hub-tree-sub';
          sub.innerText = fmtB(f.size || 0);
          meta.append(nm, sub);
          const acts = document.createElement('div');
          acts.className = 'file-actions';
          const dlUrl = '/api/download/' + encodeURIComponent(fileId) + '?token=' + encodeURIComponent(tok()) + '&subpath=' + encodeURIComponent(f.rel_path);
          if (f.is_image || f.is_media) {
            const pv = document.createElement('button');
            pv.type = 'button';
            pv.className = 'btn-mini';
            pv.innerText = t.previewBtn;
            const gIdx = gallery.findIndex((g) => g.dlUrl === dlUrl);
            pv.onclick = () => openGalleryLightbox(gallery, gIdx >= 0 ? gIdx : 0);
            acts.appendChild(pv);
          }
          const dl = document.createElement('a');
          dl.className = 'btn-action';
          dl.href = dlUrl;
          dl.setAttribute('download', f.name);
          dl.innerText = t.dlBtn;
          acts.appendChild(dl);
          row.append(meta, acts);
          listHost.appendChild(row);
        });
      };
      if (files.length >= 8) {
        const inp = document.createElement('input');
        inp.type = 'search';
        inp.className = 'hub-filter-input';
        inp.style.maxWidth = 'none';
        inp.placeholder = t.filterPh;
        inp.oninput = () => renderTreeRows(inp.value);
        body.appendChild(inp);
      }
      body.appendChild(listHost);
      renderTreeRows('');
    } catch (_) {
      body.innerText = t.err;
    }
  }

  function dismissPairToast(peerId, requestId){
    const toast = document.getElementById('hubPairToast');
    if (!toast) return;
    if (!peerId && !requestId) { toast.remove(); return; }
    if (peerId && toast.dataset.fromId === peerId) { toast.remove(); return; }
    if (requestId && toast.dataset.requestId === requestId) { toast.remove(); }
  }

  function syncPairToastWithPeers(){
    const toast = document.getElementById('hubPairToast');
    if (!toast) return;
    const fromId = toast.dataset.fromId || '';
    const reqId = toast.dataset.requestId || '';
    const peer = st.peers.find((x) => x.id === fromId);
    if (!peer || peer.paired || !peer.pending_in || (reqId && peer.pending_in.request_id !== reqId)) {
      toast.remove();
    }
  }

  function showPairToast(p){
    if (!p || !p.from_id) return;
    const t = tr();
    const old = document.getElementById('hubPairToast');
    if (old) old.remove();
    const bar = document.createElement('div');
    bar.id = 'hubPairToast';
    bar.className = 'hub-toast-banner';
    bar.dataset.fromId = p.from_id || '';
    bar.dataset.requestId = p.request_id || '';
    bar.setAttribute('role', 'alert');
    bar.setAttribute('aria-live', 'assertive');
    const msg = document.createElement('span');
    msg.innerText = t.incomingPair.replace('{name}', p.from_name || '') + ' ' + fmtCode(p.code || '');
    const acts = document.createElement('div');
    acts.className = 'file-actions';
    const acc = document.createElement('button');
    acc.type = 'button';
    acc.className = 'btn-action';
    acc.innerText = t.accept;
    acc.onclick = () => { bar.remove(); apiPost('/api/peers/pair-respond', { request_id: p.request_id, accept: true }); };
    const rej = document.createElement('button');
    rej.type = 'button';
    rej.className = 'btn-mini';
    rej.innerText = t.reject;
    rej.onclick = () => { bar.remove(); apiPost('/api/peers/pair-respond', { request_id: p.request_id, accept: false }); };
    acts.append(acc, rej);
    bar.append(msg, acts);
    document.body.appendChild(bar);
    setTimeout(() => { if (bar.parentNode) bar.remove(); }, 30000);
  }

  function renderSessionWarnBar(){
    const old = document.getElementById('hubSessionWarnBar');
    if (!st.sessionWarnSec || st.sessionWarnSec <= 0) {
      if (old) old.remove();
      return;
    }
    const t = tr();
    let bar = old;
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'hubSessionWarnBar';
      bar.className = 'hub-session-bar';
      bar.setAttribute('role', 'status');
      bar.setAttribute('aria-live', 'polite');
      const sec = document.getElementById('peerSection');
      if (sec && sec.parentNode) sec.parentNode.insertBefore(bar, sec);
      else document.body.prepend(bar);
    }
    bar.innerHTML = '';
    const txt = document.createElement('span');
    txt.innerText = t.sessionWarn.replace('{sec}', String(Math.max(1, Math.round(st.sessionWarnSec))));
    const ext = document.createElement('button');
    ext.type = 'button';
    ext.className = 'btn-mini';
    ext.innerText = t.extendBtn;
    ext.onclick = async () => {
      const r = await apiPost('/api/session/extend', {});
      if (r.ok) { st.sessionWarnSec = 0; renderSessionWarnBar(); }
    };
    bar.append(txt, ext);
  }

  function guessDeviceName(){
    const ua = navigator.userAgent || '';
    let os = 'Web';
    if (/iPhone/i.test(ua)) os = 'iPhone';
    else if (/iPad/i.test(ua)) os = 'iPad';
    else if (/Android/i.test(ua)) os = 'Android';
    else if (/Windows/i.test(ua)) os = 'Windows';
    else if (/Mac OS X/i.test(ua)) os = 'macOS';
    else if (/Linux/i.test(ua)) os = 'Linux';
    let br = 'Browser';
    if (/Edg\//i.test(ua)) br = 'Edge';
    else if (/Chrome\//i.test(ua)) br = 'Chrome';
    else if (/Firefox\//i.test(ua)) br = 'Firefox';
    else if (/Safari\//i.test(ua)) br = 'Safari';
    return br + ' · ' + os;
  }

  function pushFeed(peerId, item){
    if (!st.feeds[peerId]) st.feeds[peerId] = [];
    if (item.uid && st.feeds[peerId].some((x) => x.uid === item.uid)) return;
    if (!item.ts) item.ts = Date.now();
    st.feeds[peerId].push(item);
  }

  async function apiPost(path, body){
    return fetch(path + '?token=' + encodeURIComponent(tok()), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  function showComposerError(msg){
    st.composerError = msg || '';
    const el = document.getElementById('hubComposerErr');
    const txt = document.getElementById('hubComposerErrText');
    if (el && txt) {
      txt.innerText = st.composerError;
      el.classList.toggle('hidden', !st.composerError);
    }
  }

  function copyIconValue(val, btn, t){
    const done = () => {
      btn.innerHTML = ICO.checkmark;
      btn.classList.add('copied');
      btn.title = t.copied;
      btn.setAttribute('aria-label', t.copied);
      clearTimeout(btn._cpTimer);
      btn._cpTimer = setTimeout(() => {
        btn.innerHTML = ICO.copy;
        btn.classList.remove('copied');
        btn.title = t.copy;
        btn.setAttribute('aria-label', t.copy);
      }, 1500);
    };
    const fallback = () => {
      const ta = document.createElement('textarea');
      ta.value = val;
      ta.readOnly = true;
      ta.style.position = 'fixed';
      ta.style.top = '0';
      ta.style.left = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      try { ta.setSelectionRange(0, 99999); } catch (_) {}
      try { if (document.execCommand('copy')) done(); } catch (_) {}
      document.body.removeChild(ta);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(done).catch(fallback);
      return;
    }
    fallback();
  }

  const SEP_GAP_MS = 3600000;
  const CLUSTER_GAP_MS = 120000;
  const WIDE_GAP_MS = 900000;
  function pad2(n){ return n < 10 ? ('0' + n) : String(n); }
  function sameLocalDay(a, b){
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  }
  function needsSeparator(prevMs, atMs){
    if (!atMs || atMs <= 0) return false;
    if (prevMs == null || prevMs <= 0) return true;
    const da = new Date(prevMs);
    const db = new Date(atMs);
    if (!sameLocalDay(da, db)) return true;
    return (atMs - prevMs) >= SEP_GAP_MS;
  }
  function messageGapPx(prevMs, prevMine, atMs, isMine){
    if (prevMs == null || prevMs <= 0 || !atMs || atMs <= 0) return 0;
    if (needsSeparator(prevMs, atMs)) return 16;
    const dt = atMs - prevMs;
    if (dt < 0 || dt >= WIDE_GAP_MS) return 20;
    if (prevMine !== null && prevMine === isMine && dt <= CLUSTER_GAP_MS) return 3;
    return 12;
  }
  function formatSeparatorText(atMs, t){
    if (!atMs || atMs <= 0) return '';
    const d = new Date(atMs);
    const now = new Date();
    const clock = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    if (sameLocalDay(d, now)) return (t.todayAt || 'Hôm nay {time}').replace('{time}', clock);
    const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    if (sameLocalDay(d, yest)) return (t.yesterdayAt || 'Hôm qua {time}').replace('{time}', clock);
    const dd = pad2(d.getDate()) + '/' + pad2(d.getMonth() + 1) + (d.getFullYear() === now.getFullYear() ? '' : ('/' + d.getFullYear()));
    return dd + ' ' + clock;
  }
  function formatFullTimestamp(atMs, t){
    if (!atMs || atMs <= 0) return '';
    const d = new Date(atMs);
    const clock = pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    return (t.fullTimeFmt || '{time} · {d} Tháng {m}, {y}')
      .replace('{time}', clock)
      .replace('{d}', String(d.getDate()))
      .replace('{m}', String(d.getMonth() + 1))
      .replace('{y}', String(d.getFullYear()));
  }
  function buildTimeSeparator(atMs, t){
    const label = formatSeparatorText(atMs, t);
    if (!label) return null;
    const el = document.createElement('div');
    el.className = 'hub-time-sep';
    el.innerText = label;
    return el;
  }

  function buildTextBubble(text, isMine, t, tsMs){
    const row = document.createElement('div');
    row.className = 'hub-text-row ' + (isMine ? 'mine' : 'theirs');
    const card = document.createElement('div');
    card.className = 'hub-text-bubble ' + (isMine ? 'mine' : 'theirs');
    if (tsMs && tsMs > 0) card.title = formatFullTimestamp(tsMs, t);
    const bd = document.createElement('div');
    bd.className = 'text-body';
    const g = window.ZclGuest;
    if (g && g.appendLinkSafeText) g.appendLinkSafeText(bd, text || '');
    else bd.innerText = text || '';
    card.appendChild(bd);
    const cp = document.createElement('button');
    cp.type = 'button';
    cp.className = 'hub-copy-ico';
    cp.title = t.copy;
    cp.setAttribute('aria-label', t.copy);
    cp.innerHTML = ICO.copy;
    cp.onclick = () => copyIconValue(text || '', cp, t);
    row.appendChild(card);
    row.appendChild(cp);
    return row;
  }

  function syncShellAndDrawerDot(){
    const shell = document.getElementById('appShell');
    const drawerBtn = document.getElementById('drawerBtn');
    const hubOn = st.hubEnabled !== false;
    if (!hubOn && st.selected !== 'host') st.selected = 'host';
    if (drawerBtn) drawerBtn.classList.toggle('hidden', !hubOn);
    if (shell) {
      const single = !hubOn || st.peers.length === 0;
      shell.classList.toggle('single-host', single);
      if (!hubOn || !single) shell.classList.remove('show-sidebar');
    }
    const dot = document.getElementById('drawerUnreadDot');
    if (dot) {
      const g = window.ZclGuest;
      const hs = (g && g.getHostState) ? g.getHostState() : null;
      const hostUnc = (hubOn && st.selected !== 'host' && hs) ? (hs.hostUnread || 0) : 0;
      let peerUnc = 0;
      if (hubOn) {
        st.peers.forEach((p) => {
          if (st.selected !== p.id) peerUnc += (st.unread[p.id] || 0) + (p.pending_in ? 1 : 0);
        });
      }
      dot.classList.toggle('hidden', (hostUnc + peerUnc) <= 0);
    }
  }

  function syncHeader(){
    const t = tr();
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : null;
    const logo = document.getElementById('hdrLogo');
    const av = document.getElementById('hdrAvatar');
    const title = document.getElementById('hdrTitle');
    const info = document.getElementById('peerInfo');
    const unp = document.getElementById('hdrUnpairBtn');
    const scope = document.getElementById('scopeBadge');
    syncShellAndDrawerDot();
    if (st.selected === 'host') {
      const offline = !!(hs && (hs.expired || hs.connLost));
      if (logo) logo.classList.add('hidden');
      if (av) {
        av.innerHTML = deviceIcon(st.hostName) + '<span class="hub-dot' + (offline ? ' offline' : '') + '"></span>';
        av.classList.remove('hidden');
      }
      if (title) title.innerText = st.hostName;
      if (info) {
        if (hs && hs.expired) info.innerText = t.statusOffline;
        else if (hs && hs.connLost) info.innerText = t.reconnecting;
        else info.innerText = t.statusOnline;
      }
      if (unp) unp.classList.add('hidden');
      if (typeof window.updateScopeBadge === 'function') window.updateScopeBadge();
      return;
    }
    const peer = st.peers.find((p) => p.id === st.selected);
    if (!peer) return;
    if (logo) logo.classList.add('hidden');
    if (av) { av.innerHTML = deviceIcon(peer.name) + '<span class="hub-dot"></span>'; av.classList.remove('hidden'); }
    if (title) title.innerText = peer.name;
    if (info) info.innerText = t.statusOnline;
    if (scope) scope.classList.add('hidden');
    if (unp) {
      unp.title = t.unpair;
      unp.setAttribute('aria-label', t.unpair);
      unp.innerHTML = ICO.link_dismiss;
      unp.classList.toggle('hidden', !peer.paired);
    }
  }

  function selectTarget(id){
    st.selected = id;
    st.confirmUnpairId = '';
    st.composerError = '';
    if (id === 'host') {
      if (window.ZclGuest && window.ZclGuest.clearHostUnread) window.ZclGuest.clearHostUnread();
    } else {
      st.unread[id] = 0;
      dismissPairToast(id, '');
    }
    delete st.flashUntil[id];
    closeDrawer();
    const ps = document.getElementById('peerSection');
    if (ps) ps.classList.remove('hidden');
    if (id === 'host') {
      st.renderedPeer = '';
      st.renderedPaired = null;
      renderHostSection(true);
    } else {
      st.renderedHostScope = null;
      renderPeerSection(true);
    }
    syncHeader();
    renderSidebar();
  }

  function toggleDrawer(){
    if (window.innerWidth >= 768) {
      const shell = document.getElementById('appShell');
      if (shell && shell.classList.contains('single-host')) shell.classList.toggle('show-sidebar');
      return;
    }
    const sb = document.getElementById('hubSidebar');
    const bd = document.getElementById('hubBackdrop');
    const open = sb ? sb.classList.toggle('open') : false;
    if (bd) bd.classList.toggle('hidden', !open);
  }

  function closeDrawer(){
    const sb = document.getElementById('hubSidebar');
    const bd = document.getElementById('hubBackdrop');
    if (sb) sb.classList.remove('open');
    if (bd) bd.classList.add('hidden');
  }

  function makeAvatar(name, offline){
    const wrap = document.createElement('div');
    wrap.className = 'hub-av-wrap';
    const av = document.createElement('div');
    av.className = 'hub-av';
    av.innerHTML = deviceIcon(name);
    wrap.appendChild(av);
    const dot = document.createElement('span');
    dot.className = 'hub-dot' + (offline ? ' offline' : '');
    wrap.appendChild(dot);
    return wrap;
  }

  function flashPeer(id){
    if (!id) return;
    st.flashUntil[id] = Date.now() + 1800;
    if (st._flashTimers[id]) clearTimeout(st._flashTimers[id]);
    st._flashTimers[id] = setTimeout(() => {
      delete st._flashTimers[id];
      if ((st.flashUntil[id] || 0) <= Date.now()) {
        delete st.flashUntil[id];
        renderSidebar();
      }
    }, 1850);
  }

  function renderPeerListEl(list, t){
    list.innerHTML = '';
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : null;
    const hostOffline = !!(hs && (hs.expired || hs.connLost));
    const hostUnc = (st.selected !== 'host' && hs) ? (hs.hostUnread || 0) : 0;

    const sec = document.createElement('div');
    sec.className = 'hub-sec-label';
    sec.innerText = t.devicesSec.replace('{n}', String(1 + st.peers.length));
    list.appendChild(sec);

    const hostBtn = document.createElement('button');
    hostBtn.type = 'button';
    hostBtn.className = 'hub-peer-card' + (st.selected === 'host' ? ' active' : '') + ((st.flashUntil['host'] || 0) > Date.now() ? ' has-new' : '');
    hostBtn.onclick = () => selectTarget('host');
    hostBtn.appendChild(makeAvatar(st.hostName, hostOffline));
    const hInfo = document.createElement('div');
    hInfo.className = 'hub-peer-info';
    const hNm = document.createElement('div');
    hNm.className = 'hub-peer-name';
    hNm.innerText = st.hostName;
    const hSub = document.createElement('div');
    hSub.className = 'hub-peer-sub';
    hSub.innerText = hostOffline ? t.statusOffline : t.statusOnline;
    hInfo.appendChild(hNm);
    hInfo.appendChild(hSub);
    hostBtn.appendChild(hInfo);
    if (hostUnc > 0) {
      const b = document.createElement('span');
      b.className = 'hub-pill unread';
      b.innerText = hostUnc > 9 ? '9+' : String(hostUnc);
      hostBtn.appendChild(b);
    }
    list.appendChild(hostBtn);

    if (st.peers.length === 0) {
      const em = document.createElement('div');
      em.className = 'hub-empty';
      em.innerText = t.noPeers;
      list.appendChild(em);
    } else {
      st.peers.forEach((p) => {
        const card = document.createElement('button');
        card.type = 'button';
        const hasNew = (st.flashUntil[p.id] || 0) > Date.now();
        card.className = 'hub-peer-card' + (st.selected === p.id ? ' active' : '') + (hasNew ? ' has-new' : '');
        card.onclick = () => selectTarget(p.id);
        card.appendChild(makeAvatar(p.name, false));
        const info = document.createElement('div');
        info.className = 'hub-peer-info';
        const nm = document.createElement('div');
        nm.className = 'hub-peer-name';
        nm.innerText = p.name;
        const sub = document.createElement('div');
        sub.className = 'hub-peer-sub';
        sub.innerText = t.statusOnline;
        info.appendChild(nm);
        info.appendChild(sub);
        card.appendChild(info);
        const unc = st.unread[p.id] || 0;
        if (unc > 0) {
          const b = document.createElement('span');
          b.className = 'hub-pill unread';
          b.innerText = unc > 9 ? '9+' : String(unc);
          card.appendChild(b);
        } else if (p.pending_in || p.pending_out) {
          const b = document.createElement('span');
          b.className = 'hub-pill';
          b.innerText = t.pendingBadge;
          card.appendChild(b);
        }
        list.appendChild(card);
      });
    }
  }

  function renderMyBoxEl(myBox, t){
    myBox.innerHTML = '';
    if (st.editingName) {
      const row = document.createElement('div');
      row.className = 'hub-edit-row';
      const inp = document.createElement('input');
      inp.id = 'hubNameInput';
      inp.value = st.myName;
      inp.maxLength = 48;
      const doSave = async () => {
        const val = inp.value.trim();
        if (val) {
          const r = await apiPost('/api/peers/register', { name: val });
          if (r.ok) {
            const d = await r.json();
            st.myName = d.name || val;
            try { localStorage.setItem('zcl_peer_name', st.myName); } catch (_) {}
          }
        }
        st.editingName = false;
        renderSidebar(true);
      };
      const doCancel = () => { st.editingName = false; renderSidebar(true); };
      inp.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); doSave(); }
        else if (e.key === 'Escape') { e.preventDefault(); doCancel(); }
      });
      const sv = document.createElement('button');
      sv.type = 'button';
      sv.className = 'btn-mini';
      sv.innerText = t.save;
      sv.onclick = doSave;
      const cn = document.createElement('button');
      cn.type = 'button';
      cn.className = 'btn-mini';
      cn.innerText = t.cancel;
      cn.onclick = doCancel;
      row.append(inp, sv, cn);
      myBox.appendChild(row);
      requestAnimationFrame(() => { inp.focus(); inp.select(); });
    } else {
      const row = document.createElement('div');
      row.className = 'hub-my-row';
      const left = document.createElement('div');
      left.className = 'hub-my-left';
      const dot = document.createElement('span');
      dot.className = 'hub-dot-inline';
      const nm = document.createElement('span');
      nm.className = 'hub-my-name';
      nm.innerText = st.myName || '...';
      left.append(dot, nm);
      const ed = document.createElement('button');
      ed.type = 'button';
      ed.className = 'hub-icon-mini';
      ed.title = t.renameTip;
      ed.setAttribute('aria-label', t.renameTip);
      ed.innerHTML = ICO_EDIT;
      ed.onclick = () => { st.editingName = true; renderSidebar(true); };
      row.append(left, ed);
      myBox.appendChild(row);
    }
  }

  function renderSidebar(forceBox){
    const sb = document.getElementById('hubSidebar');
    if (!sb) return;
    const t = tr();
    let list = document.getElementById('hubPeerList');
    let myBox = document.getElementById('hubMyBox');
    if (!list || !myBox) {
      sb.innerHTML = '';
      const brand = document.createElement('div');
      brand.className = 'hub-brand-bar';
      brand.innerHTML = '<img src="/logo.svg" alt="" width="32" height="32"><span>ZCL Teleport</span>';
      sb.appendChild(brand);
      list = document.createElement('div');
      list.className = 'hub-peer-list';
      list.id = 'hubPeerList';
      sb.appendChild(list);
      myBox = document.createElement('div');
      myBox.className = 'hub-my-box';
      myBox.id = 'hubMyBox';
      sb.appendChild(myBox);
      forceBox = true;
    }
    renderPeerListEl(list, t);
    if (forceBox || (!st.editingName && !document.getElementById('hubNameInput'))) {
      renderMyBoxEl(myBox, t);
    }
    syncShellAndDrawerDot();
  }

  function relayStatusText(r){
    const t = tr();
    if (r.status === 'done') return fmtB(r.size);
    if (r.status === 'error') return fmtB(r.size) + ' · ' + (r.reason || t.err);
    if (r.status === 'uploading') return fmtB(r.size) + ' · ' + t.sending.replace('{p}', String(r.pct || 0));
    if (r.status === 'ready') return fmtB(r.size) + ' · ' + (r.from_id === st.myId ? t.waitRecv : t.readyDl);
    if (r.from_id === st.myId && r.mode === 'stream') return fmtB(r.size) + ' · ' + t.waitRecv;
    if (r.to_id === st.myId && r.mode === 'buffer' && r.status === 'waiting') return fmtB(r.size) + ' · ' + t.waitSender;
    return fmtB(r.size);
  }

  function isImageFile(f){
    if (!f) return false;
    const tp = String(f.type || '').toLowerCase();
    const nm = String(f.name || '').toLowerCase();
    if (tp === 'image/svg+xml' || /\.svg$/.test(nm)) return false;
    return tp.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|ico)$/.test(nm);
  }

  function stageFilesFor(targetKey, fileList){
    const list = Array.from(fileList || []);
    if (!list.length) return;
    const bucket = st.stagedFiles[targetKey] || (st.stagedFiles[targetKey] = []);
    list.forEach((f) => {
      const dup = bucket.some((it) => it.file && it.file.name === f.name && it.file.size === f.size && it.file.lastModified === f.lastModified);
      if (dup) return;
      const img = isImageFile(f);
      let url = '';
      if (img) {
        try { url = URL.createObjectURL(f); } catch (_) { url = ''; }
      }
      bucket.push({ id: ++st.stageSeq, file: f, url, isImage: img });
    });
    refreshCurrentStagingTray();
  }

  async function pasteClipboardFor(targetKey, msgInp){
    const t = tr();
    const g = window.ZclGuest || {};
    const nameFn = g.pasteFilename || ((f) => f);
    showComposerError('');
    try {
      if (navigator.clipboard && typeof navigator.clipboard.read === 'function') {
        const items = await navigator.clipboard.read();
        const files = [];
        let pastedText = '';
        for (let i = 0; i < items.length; i++) {
          const types = items[i].types || [];
          const imgType = types.find((tp) => tp.startsWith('image/'));
          if (imgType) {
            const blob = await items[i].getType(imgType);
            const ext = imgType.split('/')[1] ? imgType.split('/')[1].replace(/[^a-z0-9]/gi, '') : 'png';
            const f = nameFn(new File([blob], 'image.' + (ext || 'png'), { type: imgType }));
            files.push(f);
          } else if (!pastedText && types.includes('text/plain')) {
            const tb = await items[i].getType('text/plain');
            pastedText = (await tb.text()) || '';
          }
        }
        if (files.length) {
          stageFilesFor(targetKey, files);
          return;
        }
        if (pastedText.trim() && msgInp) {
          const cur = msgInp.value;
          msgInp.value = cur ? (cur + (cur.endsWith('\n') ? '' : '\n') + pastedText) : pastedText;
          msgInp.dispatchEvent(new Event('input', { bubbles: true }));
          msgInp.focus();
          return;
        }
        showComposerError(t.pasteClipEmpty);
        return;
      }
      if (navigator.clipboard && typeof navigator.clipboard.readText === 'function') {
        const txt = await navigator.clipboard.readText();
        if (txt && txt.trim() && msgInp) {
          const cur = msgInp.value;
          msgInp.value = cur ? (cur + (cur.endsWith('\n') ? '' : '\n') + txt) : txt;
          msgInp.dispatchEvent(new Event('input', { bubbles: true }));
          msgInp.focus();
          return;
        }
      }
    } catch (_) {}
    if (msgInp) msgInp.focus();
    showComposerError(t.pasteClipHint);
  }

  function removeStagedItem(targetKey, itemId){
    const bucket = st.stagedFiles[targetKey];
    if (!bucket) return;
    const idx = bucket.findIndex((x) => x.id === itemId);
    if (idx < 0) return;
    const [rm] = bucket.splice(idx, 1);
    if (rm && rm.url) { try { URL.revokeObjectURL(rm.url); } catch (_) {} }
    if (bucket.length === 0) delete st.stagedFiles[targetKey];
    refreshCurrentStagingTray();
  }

  function takeStagedFiles(targetKey){
    const bucket = st.stagedFiles[targetKey];
    if (!bucket || !bucket.length) return [];
    const files = bucket.map((x) => x.file);
    bucket.forEach((x) => { if (x.url) { try { URL.revokeObjectURL(x.url); } catch (_) {} } });
    delete st.stagedFiles[targetKey];
    refreshCurrentStagingTray();
    return files;
  }

  function refreshCurrentStagingTray(){
    const tray = document.getElementById('hubStagingTray');
    if (!tray) return;
    const targetKey = st.selected || 'host';
    const items = st.stagedFiles[targetKey] || [];
    tray.innerHTML = '';
    tray.classList.toggle('hidden', items.length === 0);
    if (items.length === 0) return;
    const t = tr();
    const addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'hub-stage-add';
    addBtn.title = t.addMoreFilesTip;
    addBtn.setAttribute('aria-label', t.addMoreFilesTip);
    addBtn.innerHTML = ICO_ADD;
    addBtn.onclick = () => {
      if (targetKey === 'host') {
        const g = window.ZclGuest;
        if (g && g.openFilePicker) g.openFilePicker();
      } else {
        const p = document.getElementById('hubPeerFilePicker');
        if (p) p.click();
      }
    };
    tray.appendChild(addBtn);
    items.forEach((it) => {
      const wrap = document.createElement('div');
      wrap.className = 'hub-stage-item';
      const card = document.createElement('div');
      card.className = 'hub-stage-card' + (it.isImage ? '' : ' is-file');
      card.title = it.file.name || '';
      if (it.isImage && it.url) {
        const im = document.createElement('img');
        im.src = it.url;
        im.alt = it.file.name || t.previewAlt;
        card.appendChild(im);
      } else {
        const ic = document.createElement('span');
        ic.innerHTML = fileIcon(false, it.file.name);
        const nm = document.createElement('span');
        nm.className = 'hub-stage-name';
        nm.innerText = it.file.name || '';
        card.append(ic, nm);
      }
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'hub-stage-rm';
      rm.title = t.removeStagedTip;
      rm.setAttribute('aria-label', t.removeStagedTip);
      rm.innerHTML = ICO.dismiss;
      rm.onclick = () => removeStagedItem(targetKey, it.id);
      wrap.append(card, rm);
      tray.appendChild(wrap);
    });
  }

  function buildSideCircleBtn(opts){
    const isLink = !!opts.href;
    const el = document.createElement(isLink ? 'a' : 'button');
    if (!isLink) el.type = 'button';
    el.className = 'hub-photo-circle-btn' + (opts.danger ? ' danger' : '');
    if (opts.href) el.href = opts.href;
    if (opts.download) el.setAttribute('download', opts.download);
    if (opts.title) {
      el.title = opts.title;
      el.setAttribute('aria-label', opts.ariaLabel || opts.title);
    }
    el.innerHTML = opts.icon || '';
    if (opts.onClick) el.onclick = opts.onClick;
    return el;
  }

  function photoGridLayoutSpec(count, compact){
    if (compact) {
      if (count <= 2) return { rows: [count], width: 268, rowH: 120 };
      if (count === 3) return { rows: [3], width: 280, rowH: 94 };
      if (count === 4) return { rows: [2, 2], width: 276, rowH: 112 };
      if (count === 5) return { rows: [3, 2], width: 280, rowH: 96 };
      if (count === 6) return { rows: [3, 3], width: 280, rowH: 94 };
      if (count === 7) return { rows: [4, 3], width: 280, rowH: 82 };
      return { rows: [4, 4], width: 280, rowH: 80 };
    }
    if (count <= 2) return { rows: [2], width: 332, rowH: 136 };
    if (count === 3) return { rows: [3], width: 470, rowH: 126 };
    if (count === 4) return { rows: [4], width: 540, rowH: 118 };
    if (count === 5) return { rows: [5], width: 580, rowH: 108 };
    if (count === 6) return { rows: [3, 3], width: 470, rowH: 116 };
    if (count === 7) return { rows: [4, 3], width: 540, rowH: 114 };
    return { rows: [4, 4], width: 540, rowH: 114 };
  }

  function fileCardMeta(name, isDir){
    if (isDir) return { cat: 'other', badge: 'DIR' };
    const dot = String(name || '').lastIndexOf('.');
    const ext = dot > 0 ? String(name).slice(dot + 1).toLowerCase() : '';
    const badge = (ext ? ext.toUpperCase().slice(0, 5) : 'FILE');
    if (ext === 'pdf') return { cat: 'pdf', badge };
    if (ext === 'doc' || ext === 'docx' || ext === 'rtf' || ext === 'odt') return { cat: 'doc', badge };
    if (ext === 'xls' || ext === 'xlsx' || ext === 'csv' || ext === 'ods') return { cat: 'sheet', badge };
    if (ext === 'ppt' || ext === 'pptx' || ext === 'odp') return { cat: 'slide', badge };
    if (ext === 'zip' || ext === 'rar' || ext === '7z' || ext === 'tar' || ext === 'gz' || ext === 'bz2' || ext === 'xz') return { cat: 'archive', badge };
    if (ext === 'mp3' || ext === 'wav' || ext === 'flac' || ext === 'ogg' || ext === 'm4a' || ext === 'aac' || ext === 'opus') return { cat: 'audio', badge };
    if (ext === 'svg') return { cat: 'svg', badge };
    if (ext === 'txt' || ext === 'md' || ext === 'json' || ext === 'xml' || ext === 'yaml' || ext === 'yml' || ext === 'py' || ext === 'js' || ext === 'ts' || ext === 'html' || ext === 'css' || ext === 'kt' || ext === 'java' || ext === 'c' || ext === 'cpp' || ext === 'rs' || ext === 'go' || ext === 'sh' || ext === 'ps1' || ext === 'bat' || ext === 'log' || ext === 'ini' || ext === 'toml' || ext === 'sql') return { cat: 'code', badge };
    return { cat: 'other', badge };
  }

  function populateFileCardEl(el, name, isDir, subtitle){
    const info = fileCardMeta(name, isDir);
    el.dataset.cat = info.cat;
    const badge = document.createElement('span');
    badge.className = 'hub-fc-badge';
    badge.innerText = info.badge;
    const ico = document.createElement('span');
    ico.className = 'hub-fc-ico';
    ico.innerHTML = fileIcon(!!isDir, name);
    const nm = document.createElement('span');
    nm.className = 'hub-fc-name';
    nm.innerText = name || '';
    el.append(badge, ico, nm);
    if (subtitle) {
      const sub = document.createElement('span');
      sub.className = 'hub-fc-sub';
      sub.innerText = subtitle;
      el.appendChild(sub);
    }
  }

  function buildSingleFileCard(name, isDir, subtitle, onClick){
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'hub-file-card';
    btn.title = subtitle ? (name + ' · ' + subtitle) : (name || '');
    btn.setAttribute('aria-label', subtitle ? (name + ' (' + subtitle + ')') : (name || ''));
    populateFileCardEl(btn, name, isDir, subtitle);
    if (onClick) btn.onclick = onClick;
    else btn.style.cursor = 'default';
    return btn;
  }

  function buildBalancedPhotoGrid(items, onOpenIndex){
    const t = tr();
    const showMax = Math.min(8, items.length);
    const compact = window.innerWidth < 768;
    const spec = photoGridLayoutSpec(showMax, compact);
    const grid = document.createElement('div');
    grid.className = 'hub-photo-grid';
    grid.style.width = 'min(' + spec.width + 'px, 74vw)';
    let cursor = 0;
    spec.rows.forEach((rowLen) => {
      const row = document.createElement('div');
      row.className = 'hub-photo-row';
      for (let j = 0; j < rowLen && cursor < showMax; j++, cursor++) {
        const idx = cursor;
        const it = items[idx];
        const tile = document.createElement('button');
        tile.type = 'button';
        tile.className = 'hub-photo-tile';
        tile.style.height = spec.rowH + 'px';
        tile.setAttribute('aria-label', it.name || t.previewAlt);
        if (it.isFileCard || !it.url) {
          tile.classList.add('is-file-tile');
          tile.title = it.name || '';
          populateFileCardEl(tile, it.name, !!it.isDir, '');
        } else if (it.isVideo || isVideoName(it.name)) {
          const v = document.createElement('video');
          v.src = it.url + '#t=0.1';
          v.muted = true;
          v.playsInline = true;
          v.preload = 'metadata';
          tile.appendChild(v);
          if (!(idx === 7 && items.length > 8)) {
            const playOv = document.createElement('span');
            playOv.className = 'hub-video-play-badge compact';
            playOv.innerHTML = PLAY_TRI_SVG;
            tile.appendChild(playOv);
          }
        } else {
          const im = document.createElement('img');
          im.src = it.url;
          im.alt = it.name || t.previewAlt;
          im.loading = 'lazy';
          tile.appendChild(im);
        }
        tile.onclick = () => onOpenIndex(idx);
        if (idx === 7 && items.length > 8) {
          const ov = document.createElement('span');
          ov.className = 'hub-thumb-more';
          ov.innerText = '+' + (items.length - 8);
          tile.appendChild(ov);
        }
        row.appendChild(tile);
      }
      grid.appendChild(row);
    });
    return grid;
  }

  function putThumbUrl(key, file){
    if (!key || !file) return '';
    if (st.thumbUrls[key]) return st.thumbUrls[key];
    const keys = Object.keys(st.thumbUrls);
    while (keys.length >= 64) {
      const oldest = keys.shift();
      if (oldest) {
        try { URL.revokeObjectURL(st.thumbUrls[oldest]); } catch (_) {}
        delete st.thumbUrls[oldest];
      }
    }
    try { st.thumbUrls[key] = URL.createObjectURL(file); } catch (_) { return ''; }
    return st.thumbUrls[key] || '';
  }

  function buildRelayCard(r){
    const t = tr();
    const isMine = r.from_id === st.myId;
    let thumbUrl = '';
    if (r.file && isImageFile(r.file)) {
      thumbUrl = putThumbUrl('r:' + r.relay_id, r.file);
    }
    if (r.status === 'done') {
      const block = document.createElement('div');
      block.className = 'hub-photo-block ' + (isMine ? 'mine' : 'theirs');
      block.dataset.relayId = r.relay_id;
      if (thumbUrl) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'hub-photo-single';
        btn.setAttribute('aria-label', r.filename || t.previewAlt);
        const im = document.createElement('img');
        im.src = thumbUrl;
        im.alt = r.filename || t.previewAlt;
        im.loading = 'lazy';
        btn.onclick = () => openGalleryLightbox([{ url: thumbUrl, dlUrl: thumbUrl, name: r.filename }], 0);
        btn.appendChild(im);
        block.appendChild(btn);
      } else {
        block.appendChild(buildSingleFileCard(r.filename, false, fmtB(r.size || 0), null));
      }
      return block;
    }

    const wrap = document.createElement('div');
    wrap.className = 'hub-msg-row ' + (isMine ? 'mine' : 'theirs');
    wrap.dataset.relayId = r.relay_id;

    const row = document.createElement('div');
    row.className = 'hub-bubble-file ' + (isMine ? 'mine' : 'theirs');
    row.dataset.role = 'card';

    let thumbEl = null;
    if (thumbUrl) {
      const th = document.createElement('img');
      th.className = 'file-thumb';
      th.src = thumbUrl;
      th.alt = t.previewAlt;
      th.onclick = () => openGalleryLightbox([{ url: thumbUrl, dlUrl: thumbUrl, name: r.filename }], 0);
      thumbEl = th;
    } else {
      const ico = document.createElement('div');
      ico.className = 'hub-file-ico';
      ico.innerHTML = fileIcon(false, r.filename);
      thumbEl = ico;
    }

    const det = document.createElement('div');
    det.className = 'file-details';
    const fn = document.createElement('div');
    fn.className = 'file-name';
    fn.title = r.filename;
    fn.innerText = r.filename;
    const meta = document.createElement('div');
    meta.className = 'file-meta';
    meta.dataset.role = 'meta';
    meta.innerText = relayStatusText(r);
    const pbg = document.createElement('div');
    pbg.className = 'progress-bar-bg hidden';
    pbg.dataset.role = 'barwrap';
    const pf = document.createElement('div');
    pf.className = 'progress-bar-fill';
    pf.dataset.role = 'bar';
    pbg.appendChild(pf);
    det.append(fn, meta, pbg);
    row.append(thumbEl, det);

    const act = document.createElement('div');
    act.className = 'hub-side-acts';
    act.dataset.role = 'act';

    wrap.append(row, act);
    syncRelayCard(wrap, r, t);
    return wrap;
  }

  function syncRelayCard(wrap, r, t){
    const card = wrap.querySelector('[data-role="card"]') || wrap;
    card.classList.toggle('error', r.status === 'error');
    const meta = wrap.querySelector('[data-role="meta"]');
    const barWrap = wrap.querySelector('[data-role="barwrap"]');
    const bar = wrap.querySelector('[data-role="bar"]');
    const act = wrap.querySelector('[data-role="act"]');
    if (meta) meta.innerText = relayStatusText(r);
    if (barWrap && bar) {
      const showBar = r.status === 'uploading';
      barWrap.classList.toggle('hidden', !showBar);
      bar.style.width = (r.pct || 0) + '%';
      bar.style.background = 'var(--accent-strong)';
    }
    if (act) {
      act.innerHTML = '';
      if (r.to_id === st.myId && (r.mode === 'stream' || r.status === 'ready') && r.status !== 'done' && r.status !== 'error') {
        act.appendChild(buildSideCircleBtn({
          href: '/api/relay/download/' + encodeURIComponent(r.relay_id) + '?token=' + encodeURIComponent(tok()),
          download: r.filename,
          icon: ICO.arrow_download,
          title: t.dlBtn,
          ariaLabel: t.dlBtn + ': ' + r.filename,
        }));
      }
      if (r.status === 'error' && r.to_id === st.myId && r.reoffer_available && r.from_id) {
        const ro = buildSideCircleBtn({
          icon: ICO.arrow_clockwise,
          title: t.reofferBtn,
          onClick: async () => {
            ro.disabled = true;
            const res = await apiPost('/api/relay/reoffer', { from_id: r.from_id, filename: r.filename });
            if (res.ok) ro.title = t.reofferSent;
            else ro.disabled = false;
          },
        });
        act.appendChild(ro);
      }
      if (r.status !== 'done' && r.status !== 'error') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => {
            r.status = 'canceled';
            if (r.xhr) { try { r.xhr.abort(); } catch (_) {} r.xhr = null; }
            r._blob = null;
            r._blobPromise = null;
            apiPost('/api/relay/cancel/' + encodeURIComponent(r.relay_id), {});
          },
        }));
      }
      act.classList.toggle('hidden', act.childElementCount === 0);
    }
  }

  function updateRelayInDom(relayId){
    const r = st.relays[relayId];
    const row = document.querySelector('[data-relay-id="' + relayId + '"]');
    if (r && row) syncRelayCard(row, r, tr());
  }

  function renderPeerFeed(peer){
    const feed = document.getElementById('hubPeerFeed');
    if (!feed) return;
    const t = tr();
    const items = st.feeds[peer.id] || [];
    const sig = items.map((it) => {
      if (it.kind === 'relay') {
        const r = st.relays[it.relay_id] || it;
        return it.uid + ':' + (r.status || '') + ':' + (r.done_count || 0);
      }
      return it.uid;
    }).join('|');
    if (st._peerFeedSig[peer.id] === sig && feed.childElementCount > 0) return;
    const wasPinned = (feed.scrollHeight - feed.scrollTop - feed.clientHeight) <= 48 || feed.childElementCount === 0;
    const prevTop = feed.scrollTop;
    st._peerFeedSig[peer.id] = sig;
    if (items.length === 0) {
      feed.innerHTML = '';
      feed._renderedPeerId = peer.id;
      feed._renderedUids = [];
      feed._prevTs = null;
      feed._prevMine = null;
      const em = document.createElement('div');
      em.className = 'empty-state';
      const txt = document.createElement('div');
      txt.innerText = isTouchLike() ? t.emptyMobile : t.emptyFeed;
      em.appendChild(txt);
      if (isTouchLike()) {
        const cta = document.createElement('button');
        cta.type = 'button';
        cta.className = 'btn-action';
        cta.innerText = t.pickFilesCta;
        cta.onclick = () => { const p = document.getElementById('hubPeerFilePicker'); if (p) p.click(); };
        em.appendChild(cta);
      }
      feed.appendChild(em);
      return;
    }
    const prevUids = Array.isArray(feed._renderedUids) ? feed._renderedUids : [];
    const canAppend = feed._renderedPeerId === peer.id
      && prevUids.length > 0
      && items.length >= prevUids.length
      && prevUids.every((u, idx) => items[idx].uid === u);
    let prevTs = null;
    let prevMine = null;
    let startIdx = 0;
    if (canAppend) {
      for (let idx = 0; idx < prevUids.length; idx++) {
        const existing = items[idx];
        if (existing.kind === 'relay') {
          const r = st.relays[existing.relay_id] || existing;
          const row = feed.querySelector('[data-relay-id="' + r.relay_id + '"]');
          if (row) syncRelayCard(row, r, t);
        }
      }
      prevTs = feed._prevTs;
      prevMine = feed._prevMine;
      startIdx = prevUids.length;
    } else {
      feed.innerHTML = '';
    }
    for (let idx = startIdx; idx < items.length; idx++) {
      const it = items[idx];
      const itemTs = Number(it.ts || 0);
      const isMine = it.kind === 'text' ? (it.from_id === st.myId) : ((st.relays[it.relay_id] || it).from_id === st.myId);
      const hasSep = itemTs > 0 && needsSeparator(prevTs, itemTs);
      const gapPx = messageGapPx(prevTs, prevMine, itemTs, isMine);
      if (hasSep) {
        const sep = buildTimeSeparator(itemTs, t);
        if (sep) {
          if (gapPx > 0) sep.style.marginTop = gapPx + 'px';
          feed.appendChild(sep);
        }
      }
      let node = null;
      if (it.kind === 'text') node = buildTextBubble(it.text || '', isMine, t, itemTs);
      else if (it.kind === 'relay') node = buildRelayCard(st.relays[it.relay_id] || it);
      if (node) {
        if (!hasSep && gapPx > 0) node.style.marginTop = gapPx + 'px';
        else if (hasSep) node.style.marginTop = '6px';
        feed.appendChild(node);
      }
      if (itemTs > 0) {
        prevTs = itemTs;
        prevMine = isMine;
      }
    }
    feed._renderedPeerId = peer.id;
    feed._renderedUids = items.map((it) => it.uid);
    feed._prevTs = prevTs;
    feed._prevMine = prevMine;
    if (wasPinned) feed.scrollTop = feed.scrollHeight;
    else feed.scrollTop = prevTop;
  }

  function syncHostUploadRow(row, u){
    const pct = u.status === 'done' ? 100 : (u.total > 0 ? Math.min(100, Math.round((u.loaded / u.total) * 100)) : 0);
    const card = row.querySelector('[data-role="card"]') || row;
    const meta = row.querySelector('[data-role="meta"]');
    const barWrap = row.querySelector('[data-role="barwrap"]');
    const bar = row.querySelector('[data-role="bar"]');
    if (meta) meta.innerText = u.metaText || '';
    if (barWrap && bar) {
      const showBar = u.status === 'uploading' || u.status === 'queued' || u.status === 'waiting_approval' || u.status === 'paused';
      barWrap.classList.toggle('hidden', !showBar);
      bar.style.width = (u.status === 'waiting_approval' ? 35 : pct) + '%';
      bar.style.background = (u.status === 'waiting_approval' || u.status === 'paused') ? 'var(--warning)' : 'var(--accent-strong)';
    }
    card.classList.toggle('error', u.status === 'error');
  }

  function syncGlobalTransferBar(){
    const bar = document.getElementById('hubGlobalTransferBar');
    const g = window.ZclGuest;
    if (!bar || !g || !g.getTransferSummary) return;
    const sum = g.getTransferSummary();
    const show = sum.activeCount > 0 || sum.pausedCount > 0;
    bar.classList.toggle('hidden', !show);
    if (!show) return;
    const t = tr();
    const meta = document.getElementById('hubGlobalXferMeta');
    const fill = document.getElementById('hubGlobalXferFill');
    const acts = document.getElementById('hubGlobalXferActs');
    if (meta) {
      const parts = [];
      if (sum.activeCount > 0) parts.push(t.globalSending.replace('{n}', String(sum.activeCount)).replace('{pct}', String(sum.pct)));
      else parts.push(t.globalPaused.replace('{n}', String(sum.pausedCount)).replace('{pct}', String(sum.pct)));
      parts.push(fmtB(sum.loadedBytes) + ' / ' + fmtB(sum.totalBytes));
      if (sum.speedText) parts.push(sum.speedText);
      if (sum.etaText) parts.push(sum.etaText);
      meta.innerText = parts.join(' · ');
    }
    if (fill) {
      fill.style.width = sum.pct + '%';
      fill.style.background = sum.activeCount > 0 ? 'var(--accent-strong)' : 'var(--warning)';
    }
    if (acts) {
      const sig = (sum.activeCount > 0 ? '1' : '0') + ':' + (sum.pausedCount > 0 ? '1' : '0') + ':' + (sum.errCount > 0 ? '1' : '0') + ':' + ((g.getLang && g.getLang()) || 'vi');
      if (acts.dataset.sig !== sig) {
        acts.dataset.sig = sig;
        acts.innerHTML = '';
        if (sum.activeCount > 0) {
          const pb = document.createElement('button');
          pb.type = 'button'; pb.className = 'btn-mini'; pb.innerText = t.pauseAll;
          pb.onclick = () => g.pauseAllUploads && g.pauseAllUploads();
          acts.appendChild(pb);
        }
        if (sum.pausedCount > 0) {
          const rb = document.createElement('button');
          rb.type = 'button'; rb.className = 'btn-action'; rb.innerText = t.resumeAll;
          rb.onclick = () => g.resumeAllUploads && g.resumeAllUploads();
          acts.appendChild(rb);
        }
        const cb = document.createElement('button');
        cb.type = 'button'; cb.className = 'btn-mini btn-danger'; cb.innerText = t.cancelAll;
        cb.onclick = () => g.cancelAllUploads && g.cancelAllUploads();
        acts.appendChild(cb);
      }
    }
  }

  function onUploadProgressTick(){
    if (st.selected !== 'host') return;
    const g = window.ZclGuest;
    const feed = document.getElementById('hubHostFeed');
    if (!g || !g.getHostState || !feed) return;
    const hs = g.getHostState();
    const uploads = hs.uploads || [];
    const t = tr();
    const batchGroups = {};
    uploads.forEach((u) => {
      if (u.batchId) {
        if (!batchGroups[u.batchId]) batchGroups[u.batchId] = [];
        batchGroups[u.batchId].push(u);
      }
    });
    uploads.forEach((u) => {
      if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
      const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
      if (row) syncHostUploadRow(row, u);
    });
    Object.keys(batchGroups).forEach((bid) => {
      const items = batchGroups[bid];
      if (items.length < 2) return;
      const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
      if (bRow) syncHostUploadBatchRow(bRow, items, t);
    });
    syncGlobalTransferBar();
  }

  function isVideoUpload(u){
    if (!u || !u.file) return false;
    const f = u.file;
    return !!(f.type && f.type.startsWith('video/')) || isVideoName(f.name || u.relPath || '');
  }

  function getUploadThumbUrl(u){
    if (!u || !u.file) return '';
    const f = u.file;
    const isImg = (f.type && f.type.startsWith('image/')) || /\.(png|jpe?g|webp|gif|bmp|ico)$/i.test(f.name || '');
    const isVid = isVideoUpload(u);
    if (!isImg && !isVid) return '';
    return putThumbUrl(u.uid, f);
  }

  function syncHostUploadBatchRow(row, items, t){
    const totalCount = items.length;
    const doneCount = items.filter((u) => u.status === 'done').length;
    const errCount = items.filter((u) => u.status === 'error' || u.status === 'canceled').length;
    const activeCount = items.filter((u) => u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval').length;
    const activeItems = items.filter((u) => u.status !== 'canceled');
    const totalBytes = activeItems.reduce((a, u) => a + (u.total || 0), 0);
    const doneBytes = activeItems.reduce((a, u) => a + (u.status === 'done' ? (u.total || 0) : (u.loaded || 0)), 0);
    const allBytes = items.reduce((a, u) => a + (u.total || 0), 0);
    const pct = totalBytes > 0 ? Math.min(100, Math.round((doneBytes / totalBytes) * 100)) : (activeCount === 0 ? 100 : 0);

    const meta = row.querySelector('[data-role="batch-meta"]');
    const barWrap = row.querySelector('[data-role="batch-barwrap"]');
    const bar = row.querySelector('[data-role="batch-bar"]');
    if (meta) {
      if (activeCount > 0) meta.innerText = t.sendingBatch.replace('{done}', String(doneCount)).replace('{total}', String(totalCount)).replace('{pct}', String(pct));
      else if (errCount > 0) meta.innerText = t.batchHasErrors.replace('{done}', String(doneCount)).replace('{total}', String(totalCount)).replace('{err}', String(errCount));
      else meta.innerText = t.sentBatch.replace('{total}', String(totalCount)).replace('{size}', fmtB(allBytes));
    }
    if (barWrap && bar) {
      barWrap.classList.toggle('hidden', activeCount === 0);
      bar.style.width = pct + '%';
      bar.style.background = 'var(--accent-strong)';
    }
    const card = row.querySelector('[data-role="card"]') || row;
    card.classList.toggle('error', activeCount === 0 && errCount > 0);
    items.forEach((u) => {
      const subRow = row.querySelector('[data-upload-uid="' + u.uid + '"]');
      if (subRow) syncHostUploadRow(subRow, u);
    });
  }

  function renderHostFeed(hs){
    const feed = document.getElementById('hubHostFeed');
    if (!feed || !hs) return;
    const t = tr();
    const g = window.ZclGuest || {};
    const gt = g.i18n ? g.i18n() : {};
    const files = hs.files || [];
    const texts = hs.texts || [];
    const uploads = hs.uploads || [];

    const zipBar = document.getElementById('hubHostZipBar');
    const zipBtn = document.getElementById('hubHostZipBtn');
    const zipSelBtn = document.getElementById('hubHostZipSelBtn');
    const zipCnt = document.getElementById('hubHostZipCnt');
    const filterInp = document.getElementById('hubFileFilter');
    const validFileIds = new Set(files.map((f) => f.id));
    Object.keys(st.selectedFileIds).forEach((fid) => { if (!validFileIds.has(fid)) delete st.selectedFileIds[fid]; });
    const pickedIds = Object.keys(st.selectedFileIds).filter((fid) => st.selectedFileIds[fid]);
    if (zipBar && zipBtn && zipCnt) {
      if (files.length >= 2) {
        zipBar.classList.remove('hidden');
        zipCnt.innerText = t.sharedCount.replace('{n}', String(files.length));
        zipBtn.href = '/api/download-zip?token=' + encodeURIComponent(tok());
        zipBtn.setAttribute('download', 'teleport-files.zip');
        zipBtn.innerText = t.dlAll;
        if (zipSelBtn) {
          if (pickedIds.length > 0) {
            zipSelBtn.classList.remove('hidden');
            zipSelBtn.href = '/api/download-zip?ids=' + encodeURIComponent(pickedIds.join(',')) + '&token=' + encodeURIComponent(tok());
            zipSelBtn.setAttribute('download', 'teleport-selected.zip');
            zipSelBtn.innerText = t.dlSelectedZip.replace('{n}', String(pickedIds.length));
          } else {
            zipSelBtn.classList.add('hidden');
          }
        }
        if (filterInp) filterInp.placeholder = t.filterPh;
        const hasLarge = files.some((f) => !f.is_dir && Number(f.size || 0) >= 4294967295);
        let noteEl = document.getElementById('hubZipLargeNote');
        if (hasLarge) {
          if (!noteEl) {
            noteEl = document.createElement('span');
            noteEl.id = 'hubZipLargeNote';
            noteEl.className = 'hub-zip-note';
            zipBar.appendChild(noteEl);
          }
          noteEl.innerText = t.zipLargeWarn;
        } else if (noteEl) {
          noteEl.remove();
        }
      } else {
        zipBar.classList.add('hidden');
        st.fileFilter = '';
      }
    }

    syncGlobalTransferBar();

    const expBar = document.getElementById('hubHostBanner');
    if (expBar) {
      expBar.setAttribute('role', 'alert');
      expBar.setAttribute('aria-live', 'polite');
      if (hs.expired) {
        expBar.className = 'hub-host-bar expired';
        if (hs.expiredReason === 'closed') expBar.innerText = gt.expiredClosed || '';
        else if (hs.expiredReason === 'timeout') expBar.innerText = gt.expiredTimeout || gt.expiredClosed || '';
        else expBar.innerText = gt.expiredOneShot || '';
      } else if (hs.connLost) {
        expBar.className = 'hub-host-bar warn';
        expBar.innerHTML = '';
        const msg = document.createElement('span');
        msg.innerText = gt.connLost || '';
        const recBtn = document.createElement('button');
        recBtn.type = 'button';
        recBtn.className = 'btn-mini';
        recBtn.innerText = t.reconnectBtn;
        recBtn.onclick = () => g.reconnectEvents && g.reconnectEvents();
        expBar.append(msg, recBtn);
      } else {
        expBar.className = 'hub-host-bar hidden';
      }
    }

    const batchGroups = {};
    uploads.forEach((u) => {
      if (u.batchId) {
        if (!batchGroups[u.batchId]) batchGroups[u.batchId] = [];
        batchGroups[u.batchId].push(u);
      }
    });

    const lng = (g.getLang && g.getLang()) || 'vi';
    const expSig = Object.keys(st.expandedBatches).filter((k) => st.expandedBatches[k]).sort().join(',');
    const selSig = pickedIds.sort().join(',');
    const isMobLayout = window.innerWidth < 768 ? 'm' : 'd';
    const sig = [
      lng,
      isMobLayout,
      hs.expired ? '1' : '0',
      hs.connLost ? '1' : '0',
      st.fileFilter || '',
      selSig,
      files.map((f) => f.id + (st.downloadedIds[f.id] ? 'd' : '')).join(','),
      texts.map((m) => m.id).join(','),
      uploads.map((u) => u.uid + ':' + u.status).join(','),
      expSig
    ].join('|');

    if (sig === st._hostFeedSig) {
      uploads.forEach((u) => {
        if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
        const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
        if (row) syncHostUploadRow(row, u);
      });
      Object.keys(batchGroups).forEach((bid) => {
        const items = batchGroups[bid];
        if (items.length < 2) return;
        const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
        if (bRow) syncHostUploadBatchRow(bRow, items, t);
      });
      return;
    }
    const wasNearBottom = (feed.scrollHeight - feed.scrollTop - feed.clientHeight) < 120 || !st._lastHostCountKey;
    const prevTop = feed.scrollTop;
    st._hostFeedSig = sig;
    const countKey = files.length + ':' + texts.length + ':' + uploads.length;
    const shouldScroll = !!st._forceHostScroll || (st._lastHostCountKey !== countKey && wasNearBottom);
    st._forceHostScroll = false;
    st._lastHostCountKey = countKey;
    const envSig = [lng, isMobLayout, hs.expired ? '1' : '0', hs.connLost ? '1' : '0', st.fileFilter || '', selSig, expSig].join('|');

    if (files.length === 0 && texts.length === 0 && uploads.length === 0) {
      feed.innerHTML = '';
      feed._renderedEnvSig = envSig;
      feed._renderedKeys = [];
      feed._prevHostTs = null;
      feed._prevHostMine = null;
      const em = document.createElement('div');
      em.className = 'empty-state';
      const txt = document.createElement('div');
      txt.innerText = hs.scope === 'drop_only'
        ? t.emptyDropOnly
        : (isTouchLike() ? t.emptyMobile : t.emptyHostFeed);
      em.appendChild(txt);
      if (hs.scope !== 'send_only' && !hs.expired && isTouchLike()) {
        const brow = document.createElement('div');
        brow.className = 'btn-row';
        const pick = document.createElement('button');
        pick.type = 'button';
        pick.className = 'btn-action';
        pick.innerText = t.pickFilesCta;
        pick.onclick = () => g.openFilePicker && g.openFilePicker();
        const cam = document.createElement('button');
        cam.type = 'button';
        cam.className = 'btn-select-secondary';
        cam.innerText = t.takePhotoCta;
        cam.onclick = () => g.openCameraPicker && g.openCameraPicker();
        brow.append(pick, cam);
        em.appendChild(brow);
      }
      feed.appendChild(em);
      return;
    }

    function hostOrderOf(key){
      if (!st._hostOrder[key]) st._hostOrder[key] = ++st._hostSeq;
      return st._hostOrder[key];
    }
    function hostTsOf(key, explicitMs){
      if (explicitMs && explicitMs > 0) {
        st._hostTs[key] = explicitMs;
        return explicitMs;
      }
      if (!st._hostTs[key]) st._hostTs[key] = Date.now();
      return st._hostTs[key];
    }
    const timeline = [];
    const filterQ = (st.fileFilter || '').trim().toLowerCase();
    files.forEach((f) => {
      if (filterQ && !(f.name || '').toLowerCase().includes(filterQ)) return;
      const k = 'f:' + f.id;
      const explicit = f.created_at ? (Number(f.created_at) * 1000) : 0;
      timeline.push({ kind: 'file', item: f, seq: hostOrderOf(k), ts: hostTsOf(k, explicit) });
    });
    texts.forEach((m) => {
      const k = 't:' + m.id;
      const explicit = m.created_at ? (Number(m.created_at) * 1000) : 0;
      timeline.push({ kind: 'text', item: m, seq: hostOrderOf(k), ts: hostTsOf(k, explicit) });
    });
    const seenBatches = {};
    uploads.forEach((u) => {
      const grp = u.batchId ? batchGroups[u.batchId] : null;
      if (grp && grp.length >= 2) {
        if (seenBatches[u.batchId]) return;
        seenBatches[u.batchId] = true;
        const minSeq = Math.min(...grp.map((x) => hostOrderOf('u:' + x.uid)));
        const minTs = Math.min(...grp.map((x) => hostTsOf('u:' + x.uid, Number(x.createdAt || 0))));
        timeline.push({ kind: 'upload_batch', batchId: u.batchId, items: grp, seq: minSeq, ts: minTs });
      } else {
        const k = 'u:' + u.uid;
        timeline.push({ kind: 'upload', item: u, seq: hostOrderOf(k), ts: hostTsOf(k, Number(u.createdAt || 0)) });
      }
    });
    timeline.sort((a, b) => a.seq - b.seq);

    function buildUploadSubRow(u){
      const row = document.createElement('div');
      row.className = 'hub-group-item';
      row.dataset.uploadUid = String(u.uid);
      const det = document.createElement('div');
      det.className = 'file-details';
      const fn = document.createElement('div');
      fn.className = 'file-name';
      fn.innerText = u.relPath || (u.file && u.file.name) || '';
      const meta = document.createElement('div');
      meta.className = 'file-meta';
      meta.dataset.role = 'meta';
      const pbg = document.createElement('div');
      pbg.className = 'progress-bar-bg hidden';
      pbg.dataset.role = 'barwrap';
      const pf = document.createElement('div');
      pf.className = 'progress-bar-fill';
      pf.dataset.role = 'bar';
      pbg.appendChild(pf);
      det.append(fn, meta, pbg);
      const act = document.createElement('div');
      act.className = 'hub-side-acts';
      if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') {
        if (u.status === 'uploading' || u.status === 'queued') {
          act.appendChild(buildSideCircleBtn({
            icon: ICO.pause,
            title: t.pauseBtn,
            onClick: () => g.pauseUpload && g.pauseUpload(u),
          }));
        }
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => g.cancelUpload && g.cancelUpload(u),
        }));
      } else if (u.status === 'paused') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.play,
          title: t.resumeBtn,
          onClick: () => g.resumeUpload && g.resumeUpload(u),
        }));
        act.appendChild(buildSideCircleBtn({
          icon: ICO.dismiss,
          title: t.cancel,
          danger: true,
          onClick: () => g.cancelUpload && g.cancelUpload(u),
        }));
      } else if (u.status === 'canceled' || u.status === 'error') {
        act.appendChild(buildSideCircleBtn({
          icon: ICO.arrow_clockwise,
          title: gt.retryBtn || 'Retry',
          onClick: () => g.retryUpload && g.retryUpload(u),
        }));
      }
      row.append(det, act);
      syncHostUploadRow(row, u);
      return row;
    }

    const isVisualHostFile = (f) => !!(f && !f.is_dir && (f.is_image || f.is_video || isVideoName(f.name)));
    const sharedImgGallery = files
      .filter(isVisualHostFile)
      .map((f) => ({
        id: f.id,
        url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
        dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
        name: f.name,
        isVideo: !!(f.is_video || isVideoName(f.name)),
      }));
    const uploadImgGallery = uploads
      .map((u) => ({ u, url: getUploadThumbUrl(u) }))
      .filter((x) => !!x.url)
      .map((x) => ({
        uid: x.u.uid,
        url: x.url,
        dlUrl: x.url,
        name: x.u.relPath || (x.u.file && x.u.file.name) || '',
        isVideo: isVideoUpload(x.u),
      }));

    const PHOTO_GROUP_WINDOW_MS = 5000;
    const renderTimeline = [];
    for (let ti = 0; ti < timeline.length; ti++) {
      const cur = timeline[ti];
      if (cur.kind === 'file' && cur.item) {
        const curBatch = String(cur.item.batch_id || '');
        if (curBatch) {
          const group = [cur.item];
          while (
            ti + 1 < timeline.length &&
            timeline[ti + 1].kind === 'file' &&
            timeline[ti + 1].item &&
            String(timeline[ti + 1].item.batch_id || '') === curBatch
          ) {
            ti += 1;
            group.push(timeline[ti].item);
          }
          const allImgs = group.every(isVisualHostFile);
          if (allImgs) {
            renderTimeline.push({ kind: 'photo_group', items: group, seq: cur.seq, ts: cur.ts });
          } else if (group.length >= 2) {
            renderTimeline.push({ kind: 'file_group', items: group, seq: cur.seq, ts: cur.ts });
          } else {
            renderTimeline.push(cur);
          }
        } else if (isVisualHostFile(cur.item)) {
          const imgs = [cur.item];
          let prevCreated = Number(cur.item.created_at || 0) * 1000;
          while (
            ti + 1 < timeline.length &&
            timeline[ti + 1].kind === 'file' &&
            timeline[ti + 1].item &&
            !timeline[ti + 1].item.batch_id &&
            isVisualHostFile(timeline[ti + 1].item)
          ) {
            const nextItem = timeline[ti + 1].item;
            const nextCreated = Number(nextItem.created_at || 0) * 1000;
            if (prevCreated > 0 && nextCreated > 0 && Math.abs(nextCreated - prevCreated) > PHOTO_GROUP_WINDOW_MS) {
              break;
            }
            ti += 1;
            imgs.push(nextItem);
            if (nextCreated > 0) prevCreated = nextCreated;
          }
          renderTimeline.push({ kind: 'photo_group', items: imgs, seq: cur.seq, ts: cur.ts });
        } else {
          renderTimeline.push(cur);
        }
      } else {
        renderTimeline.push(cur);
      }
    }

    function openHostFilesModal(items, zipUrl, zipName){
      const totalSz = items.reduce((acc, f) => acc + Number(f.size || 0), 0);
      const groupGal = items
        .filter(isVisualHostFile)
        .map((f) => ({
          id: f.id,
          name: f.name,
          isVideo: !!(f.is_video || isVideoName(f.name)),
          url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
          dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
        }));
      const modalRows = items.map((f) => {
        const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
        const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
        const acts = [];
        let onPreview = null;
        if (f.is_image && !f.is_dir) {
          const gi = groupGal.findIndex((x) => x.id === f.id);
          onPreview = () => openGalleryLightbox(groupGal, gi >= 0 ? gi : 0, { startInGrid: false });
          acts.push({ icon: ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
        } else if (f.is_dir) {
          acts.push({ icon: ICO.folder_open, title: t.browseBtn, closeOnClick: true, onClick: () => openFolderModal(f.id, f.name) });
        } else if (f.is_video || isVideoName(f.name) || f.is_media) {
          const gi = groupGal.findIndex((x) => x.id === f.id);
          onPreview = () => openGalleryLightbox(gi >= 0 ? groupGal : [{ url: inlineUrl, dlUrl, name: f.name, isVideo: !!(f.is_video || isVideoName(f.name)) }], gi >= 0 ? gi : 0, { startInGrid: false });
          acts.push({ icon: ICO.play, title: t.playVideoBtn, closeOnClick: true, onClick: onPreview });
        } else if (f.is_pdf || f.is_doc_preview) {
          onPreview = () => openDocPreviewModal(f.id, f.name, dlUrl, !!f.is_pdf);
          acts.push({ icon: ICO.document, title: t.readFileBtn, closeOnClick: true, onClick: onPreview });
        }
        acts.push({
          href: dlUrl,
          download: f.is_dir ? (f.name + '.zip') : f.name,
          icon: ICO.arrow_download,
          title: f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn,
          onClick: () => markFileDownloaded(f.id),
        });
        return {
          name: f.name,
          isDir: !!f.is_dir,
          thumbUrl: (f.is_image && !f.is_dir) ? inlineUrl : '',
          meta: (f.is_dir ? (gt.folderWord + ' · ') : '') + fmtB(f.size || 0),
          onPreview,
          actions: acts,
        };
      });
      openBatchFilesModal({
        title: items.length === 1 ? t.fileDetailTitle : t.fileListTitle.replace('{n}', String(items.length)),
        subtitle: fmtB(totalSz),
        rows: modalRows,
        zipUrl: items.length > 1 ? zipUrl : '',
        zipName,
        onDownloadAll: () => items.forEach((f) => markFileDownloaded(f.id)),
      });
    }

    const entryKeys = renderTimeline.map((entry) => {
      if (entry.kind === 'file') return 'f:' + entry.item.id + (st.downloadedIds[entry.item.id] ? 'd' : '');
      if (entry.kind === 'text') return 't:' + entry.item.id;
      if (entry.kind === 'upload') return 'u:' + entry.item.uid + ':' + entry.item.status;
      if (entry.kind === 'upload_batch') return 'ub:' + entry.batchId + ':' + entry.items.map((x) => x.uid + ':' + x.status).join(',');
      if (entry.kind === 'photo_group') return 'pg:' + entry.items.map((x) => x.id + (st.downloadedIds[x.id] ? 'd' : '')).join(',');
      if (entry.kind === 'file_group') return 'fg:' + entry.items.map((x) => x.id + (st.downloadedIds[x.id] ? 'd' : '')).join(',');
      return entry.kind + ':' + entry.seq;
    });
    const prevKeys = Array.isArray(feed._renderedKeys) ? feed._renderedKeys : [];
    const canAppendHost = feed._renderedEnvSig === envSig
      && prevKeys.length > 0
      && entryKeys.length >= prevKeys.length
      && prevKeys.every((k, idx) => entryKeys[idx] === k);
    let prevHostTs = null;
    let prevHostMine = null;
    let renderEntries = renderTimeline;
    if (canAppendHost) {
      prevHostTs = feed._prevHostTs;
      prevHostMine = feed._prevHostMine;
      renderEntries = renderTimeline.slice(prevKeys.length);
      uploads.forEach((u) => {
        if (u.batchId && batchGroups[u.batchId] && batchGroups[u.batchId].length >= 2) return;
        const row = feed.querySelector('[data-upload-uid="' + u.uid + '"]');
        if (row) syncHostUploadRow(row, u);
      });
      Object.keys(batchGroups).forEach((bid) => {
        const bItems = batchGroups[bid];
        if (bItems.length < 2) return;
        const bRow = feed.querySelector('[data-upload-batch="' + bid + '"]');
        if (bRow) syncHostUploadBatchRow(bRow, bItems, t);
      });
    } else {
      feed.innerHTML = '';
    }
    renderEntries.forEach((entry) => {
      const entryTs = Number(entry.ts || 0);
      const isMine = entry.kind === 'upload_batch' || entry.kind === 'upload'
        || (entry.kind === 'text' && entry.item && entry.item.sender !== 'host');
      const hasSep = entryTs > 0 && needsSeparator(prevHostTs, entryTs);
      const gapPx = messageGapPx(prevHostTs, prevHostMine, entryTs, isMine);
      const beforeCount = feed.children.length;
      if (hasSep) {
        const sep = buildTimeSeparator(entryTs, t);
        if (sep) {
          if (gapPx > 0) sep.style.marginTop = gapPx + 'px';
          feed.appendChild(sep);
        }
      }
      const afterSepCount = feed.children.length;
      if (entryTs > 0) {
        prevHostTs = entryTs;
        prevHostMine = isMine;
      }
      const _applyRowGap = () => {
        if (feed.children.length > afterSepCount) {
          const added = feed.children[afterSepCount];
          if (added) {
            if (!hasSep && gapPx > 0) added.style.marginTop = gapPx + 'px';
            else if (hasSep && afterSepCount > beforeCount) added.style.marginTop = '6px';
          }
        }
      };
      if (entry.kind === 'photo_group') {
        const imgs = entry.items;
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';

        if (imgs.length === 1) {
          const f = imgs[0];
          const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
          const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
          const isVid = !!(f.is_video || isVideoName(f.name));
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'hub-photo-single';
          btn.title = f.name + ' · ' + fmtB(f.size);
          btn.setAttribute('aria-label', f.name || t.previewAlt);
          if (isVid) {
            const v = document.createElement('video');
            v.src = inlineUrl + '#t=0.1';
            v.muted = true;
            v.playsInline = true;
            v.preload = 'metadata';
            btn.appendChild(v);
            const playOv = document.createElement('span');
            playOv.className = 'hub-video-play-badge';
            playOv.innerHTML = PLAY_TRI_SVG;
            btn.appendChild(playOv);
          } else {
            const im = document.createElement('img');
            im.src = inlineUrl;
            im.alt = f.name || t.previewAlt;
            im.loading = 'lazy';
            btn.appendChild(im);
          }
          const sIdx = sharedImgGallery.findIndex((x) => x.id === f.id);
          btn.onclick = () => openGalleryLightbox(sharedImgGallery, sIdx >= 0 ? sIdx : 0);
          block.appendChild(btn);

          const dlMediaTip = isVid ? t.downloadVideoTip : t.downloadPhotoTip;
          sideActs.appendChild(buildSideCircleBtn({
            href: dlUrl,
            download: f.name,
            icon: ICO.arrow_download,
            title: dlMediaTip,
            ariaLabel: dlMediaTip + ': ' + f.name,
            onClick: () => markFileDownloaded(f.id),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.fileDetailTip,
            ariaLabel: t.fileDetailTip + ': ' + f.name,
            onClick: () => openHostFilesModal([f], '', f.name),
          }));
          if (files.length >= 2) {
            const chk = document.createElement('input');
            chk.type = 'checkbox';
            chk.className = 'hub-file-chk';
            chk.setAttribute('aria-label', t.selectFileAria.replace('{name}', f.name || ''));
            chk.checked = !!st.selectedFileIds[f.id];
            chk.onchange = () => {
              if (chk.checked) st.selectedFileIds[f.id] = true;
              else delete st.selectedFileIds[f.id];
              renderHostFeed(hs);
            };
            sideActs.appendChild(chk);
          }
          if (st.downloadedIds[f.id]) {
            const tag = document.createElement('span');
            tag.className = 'hub-photo-dl-dot';
            tag.innerText = t.downloadedTag;
            sideActs.appendChild(tag);
          }
        } else {
          const groupIds = imgs.map((x) => x.id);
          const zipUrl = '/api/download-zip?ids=' + encodeURIComponent(groupIds.join(',')) + '&token=' + encodeURIComponent(tok());
          const groupGal = imgs.map((f) => ({
            id: f.id,
            name: f.name,
            isVideo: !!(f.is_video || isVideoName(f.name)),
            url: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1',
            dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
          }));
          const grid = buildBalancedPhotoGrid(groupGal, (idx) => {
            openGalleryLightbox(groupGal, idx, { startInGrid: true, zipUrl, zipName: 'teleport-photos.zip' });
          });
          block.appendChild(grid);

          sideActs.appendChild(buildSideCircleBtn({
            href: zipUrl,
            download: 'teleport-photos.zip',
            icon: ICO.arrow_download,
            title: t.downloadAlbumTip,
            ariaLabel: t.downloadAlbumTip,
            onClick: () => groupIds.forEach((fid) => markFileDownloaded(fid)),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.showList.replace('{n}', String(imgs.length)),
            ariaLabel: t.showList.replace('{n}', String(imgs.length)),
            onClick: () => openHostFilesModal(imgs, zipUrl, 'teleport-photos.zip'),
          }));
        }
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'file_group') {
        const grp = entry.items;
        const groupIds = grp.map((x) => x.id);
        const zipUrl = '/api/download-zip?ids=' + encodeURIComponent(groupIds.join(',')) + '&token=' + encodeURIComponent(tok());
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const groupItems = grp.map((f) => {
          const visual = isVisualHostFile(f);
          return {
            id: f.id,
            name: f.name,
            isDir: !!f.is_dir,
            isFileCard: !visual,
            isVideo: !!(f.is_video || isVideoName(f.name)),
            url: visual ? ('/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1') : '',
            dlUrl: '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()),
          };
        });
        const visualGal = groupItems.filter((x) => !x.isFileCard);
        const grid = buildBalancedPhotoGrid(groupItems, (idx) => {
          const picked = groupItems[idx];
          if (picked && !picked.isFileCard && visualGal.length > 0) {
            const gi = visualGal.findIndex((x) => x.id === picked.id);
            openGalleryLightbox(visualGal, gi >= 0 ? gi : 0, { startInGrid: visualGal.length >= 2, zipUrl, zipName: 'teleport-files.zip' });
          } else {
            openHostFilesModal(grp, zipUrl, 'teleport-files.zip');
          }
        });
        block.appendChild(grid);

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';
        sideActs.appendChild(buildSideCircleBtn({
          href: zipUrl,
          download: 'teleport-files.zip',
          icon: ICO.arrow_download,
          title: t.dlAll,
          ariaLabel: t.dlAll,
          onClick: () => groupIds.forEach((fid) => markFileDownloaded(fid)),
        }));
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.showList.replace('{n}', String(grp.length)),
          ariaLabel: t.showList.replace('{n}', String(grp.length)),
          onClick: () => openHostFilesModal(grp, zipUrl, 'teleport-files.zip'),
        }));
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'file') {
        const f = entry.item;
        const block = document.createElement('div');
        block.className = 'hub-photo-block theirs';
        const inlineUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok()) + '&inline=1';
        const dlUrl = '/api/download/' + encodeURIComponent(f.id) + '?token=' + encodeURIComponent(tok());
        const metaText = f.is_dir ? ((gt.folderTag || 'Folder') + ' · ' + fmtB(f.size)) : fmtB(f.size);
        let onCardClick = () => openHostFilesModal([f], '', f.name);
        if (f.is_dir) {
          onCardClick = () => openFolderModal(f.id, f.name);
        } else if (f.is_media) {
          onCardClick = () => openGalleryLightbox([{ url: inlineUrl, dlUrl, name: f.name, isVideo: !!(f.is_video || isVideoName(f.name)) }], 0);
        } else if (f.is_pdf || f.is_doc_preview) {
          onCardClick = () => openDocPreviewModal(f.id, f.name, dlUrl, !!f.is_pdf);
        }
        block.appendChild(buildSingleFileCard(f.name, !!f.is_dir, metaText, onCardClick));

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-photo-side-acts';
        if (f.is_dir) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.folder_open,
            title: t.browseBtn,
            ariaLabel: t.browseBtn + ': ' + f.name,
            onClick: () => openFolderModal(f.id, f.name),
          }));
        } else if (f.is_media) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.play,
            title: t.previewBtn,
            ariaLabel: t.previewBtn + ': ' + f.name,
            onClick: onCardClick,
          }));
        } else if (f.is_pdf || f.is_doc_preview) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.document,
            title: t.readFileBtn,
            ariaLabel: t.readFileBtn + ': ' + f.name,
            onClick: onCardClick,
          }));
        }
        sideActs.appendChild(buildSideCircleBtn({
          href: dlUrl,
          download: f.is_dir ? (f.name + '.zip') : f.name,
          icon: ICO.arrow_download,
          title: f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn,
          ariaLabel: (f.is_dir ? (t.dlBtn + ' (.zip)') : t.dlBtn) + ': ' + f.name,
          onClick: () => markFileDownloaded(f.id),
        }));
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.fileDetailTip,
          ariaLabel: t.fileDetailTip + ': ' + f.name,
          onClick: () => openHostFilesModal([f], '', f.name),
        }));
        if (files.length >= 2) {
          const chk = document.createElement('input');
          chk.type = 'checkbox';
          chk.className = 'hub-file-chk';
          chk.setAttribute('aria-label', t.selectFileAria.replace('{name}', f.name || ''));
          chk.checked = !!st.selectedFileIds[f.id];
          chk.onchange = () => {
            if (chk.checked) st.selectedFileIds[f.id] = true;
            else delete st.selectedFileIds[f.id];
            renderHostFeed(hs);
          };
          sideActs.appendChild(chk);
        }
        if (st.downloadedIds[f.id]) {
          const tag = document.createElement('span');
          tag.className = 'hub-photo-dl-dot';
          tag.innerText = t.downloadedTag;
          sideActs.appendChild(tag);
        }
        block.appendChild(sideActs);
        feed.appendChild(block);
      } else if (entry.kind === 'text') {
        const m = entry.item;
        feed.appendChild(buildTextBubble(m.text || '', m.sender !== 'host', t, entryTs));
      } else if (entry.kind === 'upload_batch') {
        const bid = entry.batchId;
        const items = entry.items;
        const imgItems = [];
        items.forEach((u) => {
          const url = getUploadThumbUrl(u);
          if (url) imgItems.push({ u, url });
        });
        const openUploadBatchModal = () => {
          const totalSz = items.reduce((acc, u) => acc + Number((u.file && u.file.size) || 0), 0);
          const batchGal = imgItems.map((x) => ({
            url: x.url,
            dlUrl: x.url,
            name: (x.u.file && x.u.file.name) || '',
            isVideo: isVideoUpload(x.u),
          }));
          const modalRows = items.map((u) => {
            const url = getUploadThumbUrl(u);
            const nm = u.relPath || (u.file && u.file.name) || '';
            const sz = fmtB((u.file && u.file.size) || 0);
            let stTxt = sz;
            if (u.status === 'done') stTxt = sz + ' · ' + t.done;
            else if (u.status === 'uploading') stTxt = sz + ' · ' + t.sending.replace('{p}', String(u.pct || 0));
            else if (u.status === 'paused') stTxt = sz + ' · ' + t.pauseBtn;
            else if (u.status === 'error' || u.status === 'canceled') stTxt = sz + ' · ' + t.err;
            const acts = [];
            let onPreview = null;
            if (url) {
              const gi = batchGal.findIndex((x) => x.url === url);
              onPreview = () => openGalleryLightbox(batchGal, gi >= 0 ? gi : 0, { startInGrid: false });
              acts.push({ icon: ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
            }
            if (u.status === 'uploading' || u.status === 'queued') {
              acts.push({ icon: ICO.pause, title: t.pauseBtn, closeOnClick: true, onClick: () => g.pauseUpload && g.pauseUpload(u) });
              acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
            } else if (u.status === 'paused') {
              acts.push({ icon: ICO.play, title: t.resumeBtn, closeOnClick: true, onClick: () => g.resumeUpload && g.resumeUpload(u) });
              acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
            } else if (u.status === 'canceled' || u.status === 'error') {
              acts.push({ icon: ICO.arrow_clockwise, title: gt.retryBtn || 'Retry', closeOnClick: true, onClick: () => g.retryUpload && g.retryUpload(u) });
            }
            return { name: nm, thumbUrl: url || '', meta: stTxt, onPreview, actions: acts };
          });
          openBatchFilesModal({
            title: t.fileListTitle.replace('{n}', String(items.length)),
            subtitle: fmtB(totalSz),
            rows: modalRows,
          });
        };
        const allDoneBatch = items.every((u) => u.status === 'done');
        if (allDoneBatch) {
          const block = document.createElement('div');
          block.className = 'hub-photo-block mine';
          block.dataset.uploadBatch = bid;
          const batchItems = items.map((u) => {
            const url = getUploadThumbUrl(u);
            const nm = u.relPath || (u.file && u.file.name) || '';
            return {
              uid: u.uid,
              url: url || '',
              dlUrl: url || '',
              name: nm,
              isFileCard: !url,
              isVideo: isVideoUpload(u),
            };
          });
          const batchGal = batchItems.filter((x) => !x.isFileCard);
          const grid = buildBalancedPhotoGrid(batchItems, (idx) => {
            const picked = batchItems[idx];
            if (picked && !picked.isFileCard && batchGal.length > 0) {
              const gi = batchGal.findIndex((x) => x.uid === picked.uid);
              openGalleryLightbox(batchGal, gi >= 0 ? gi : 0, { startInGrid: batchGal.length >= 2 });
            } else {
              openUploadBatchModal();
            }
          });
          const sideActs = document.createElement('div');
          sideActs.className = 'hub-photo-side-acts';
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.showList.replace('{n}', String(items.length)),
            ariaLabel: t.showList.replace('{n}', String(items.length)),
            onClick: openUploadBatchModal,
          }));
          block.append(grid, sideActs);
          feed.appendChild(block);
          return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'hub-msg-row mine';
        wrap.dataset.uploadBatch = bid;

        const row = document.createElement('div');
        row.className = 'hub-bubble-group mine';
        row.dataset.role = 'card';

        const head = document.createElement('div');
        head.className = 'hub-group-head';
        const ico = document.createElement('div');
        ico.className = 'hub-file-ico';
        ico.innerHTML = ICO.document;
        const det = document.createElement('div');
        det.className = 'file-details';
        const meta = document.createElement('div');
        meta.className = 'file-meta';
        meta.dataset.role = 'batch-meta';
        const pbg = document.createElement('div');
        pbg.className = 'progress-bar-bg hidden';
        pbg.dataset.role = 'batch-barwrap';
        const pf = document.createElement('div');
        pf.className = 'progress-bar-fill';
        pf.dataset.role = 'batch-bar';
        pbg.appendChild(pf);
        det.append(meta, pbg);
        head.append(ico, det);
        row.appendChild(head);

        if (imgItems.length > 0) {
          const batchGal = imgItems.map((x) => ({
            url: x.url,
            dlUrl: x.url,
            name: (x.u.file && x.u.file.name) || '',
            isVideo: isVideoUpload(x.u),
          }));
          row.appendChild(buildBalancedPhotoGrid(batchGal, (idx) => openGalleryLightbox(batchGal, idx, { startInGrid: batchGal.length >= 2 })));
        }

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-side-acts';
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.showList.replace('{n}', String(items.length)),
          ariaLabel: t.showList.replace('{n}', String(items.length)),
          onClick: openUploadBatchModal,
        }));
        const activeCount = items.filter((u) => u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval').length;
        const errCount = items.filter((u) => u.status === 'error' || u.status === 'canceled').length;
        if (activeCount > 0) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancelAll,
            danger: true,
            onClick: () => {
              if (!g.cancelUpload) return;
              items.forEach((u) => {
                if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') g.cancelUpload(u);
              });
            },
          }));
        } else if (errCount > 0) {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.arrow_clockwise,
            title: t.retryFailed.replace('{n}', String(errCount)),
            onClick: () => {
              if (!g.retryUpload) return;
              items.forEach((u) => {
                if (u.status === 'canceled' || u.status === 'error') g.retryUpload(u);
              });
            },
          }));
        }
        wrap.append(row, sideActs);
        syncHostUploadBatchRow(wrap, items, t);
        feed.appendChild(wrap);
      } else {
        const u = entry.item;
        const fname = u.relPath || (u.file && u.file.name) || '';
        const thumbUrl = getUploadThumbUrl(u);
        const isVidUp = isVideoUpload(u);
        const openSingleUploadModal = () => {
          const sz = fmtB((u.file && u.file.size) || 0);
          let stTxt = sz;
          if (u.status === 'done') stTxt = sz + ' · ' + t.done;
          else if (u.status === 'uploading') stTxt = sz + ' · ' + t.sending.replace('{p}', String(u.pct || 0));
          else if (u.status === 'paused') stTxt = sz + ' · ' + t.pauseBtn;
          else if (u.status === 'error' || u.status === 'canceled') stTxt = sz + ' · ' + t.err;
          const acts = [];
          let onPreview = null;
          if (thumbUrl) {
            const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
            onPreview = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0, { startInGrid: false });
            acts.push({ icon: isVidUp ? ICO.play : ICO.image, title: t.previewBtn, closeOnClick: true, onClick: onPreview });
          }
          if (u.status === 'uploading' || u.status === 'queued') {
            acts.push({ icon: ICO.pause, title: t.pauseBtn, closeOnClick: true, onClick: () => g.pauseUpload && g.pauseUpload(u) });
            acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
          } else if (u.status === 'paused') {
            acts.push({ icon: ICO.play, title: t.resumeBtn, closeOnClick: true, onClick: () => g.resumeUpload && g.resumeUpload(u) });
            acts.push({ icon: ICO.dismiss, title: t.cancel, danger: true, closeOnClick: true, onClick: () => g.cancelUpload && g.cancelUpload(u) });
          } else if (u.status === 'canceled' || u.status === 'error') {
            acts.push({ icon: ICO.arrow_clockwise, title: gt.retryBtn || 'Retry', closeOnClick: true, onClick: () => g.retryUpload && g.retryUpload(u) });
          }
          openBatchFilesModal({
            title: t.fileDetailTitle,
            subtitle: sz,
            rows: [{ name: fname, thumbUrl: isVidUp ? '' : (thumbUrl || ''), meta: stTxt, onPreview, actions: acts }],
          });
        };
        if (u.status === 'done') {
          const block = document.createElement('div');
          block.className = 'hub-photo-block mine';
          block.dataset.uploadUid = String(u.uid);
          if (thumbUrl) {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'hub-photo-single';
            btn.setAttribute('aria-label', fname || t.previewAlt);
            if (isVidUp) {
              const v = document.createElement('video');
              v.src = thumbUrl + '#t=0.1';
              v.muted = true;
              v.playsInline = true;
              v.preload = 'metadata';
              btn.appendChild(v);
              const playOv = document.createElement('span');
              playOv.className = 'hub-video-play-badge';
              playOv.innerHTML = PLAY_TRI_SVG;
              btn.appendChild(playOv);
            } else {
              const im = document.createElement('img');
              im.src = thumbUrl;
              im.alt = fname || t.previewAlt;
              im.loading = 'lazy';
              btn.appendChild(im);
            }
            const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
            btn.onclick = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0);
            block.appendChild(btn);
          } else {
            const sz = fmtB((u.file && u.file.size) || 0);
            block.appendChild(buildSingleFileCard(fname, false, sz, openSingleUploadModal));
          }
          const sideActs = document.createElement('div');
          sideActs.className = 'hub-photo-side-acts';
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.more_horizontal,
            title: t.fileDetailTip,
            ariaLabel: t.fileDetailTip + ': ' + fname,
            onClick: openSingleUploadModal,
          }));
          block.appendChild(sideActs);
          feed.appendChild(block);
          return;
        }
        const wrap = document.createElement('div');
        wrap.className = 'hub-msg-row mine';
        wrap.dataset.uploadUid = String(u.uid);

        const row = document.createElement('div');
        row.className = 'hub-bubble-file mine';
        row.dataset.role = 'card';
        if (thumbUrl && !isVidUp) {
          const tb = document.createElement('button');
          tb.type = 'button';
          tb.className = 'hub-thumb-btn';
          tb.setAttribute('aria-label', fname || t.previewAlt);
          const thumb = document.createElement('img');
          thumb.className = 'file-thumb';
          thumb.src = thumbUrl;
          thumb.alt = t.previewAlt;
          const uIdx = uploadImgGallery.findIndex((x) => x.uid === u.uid);
          tb.onclick = () => openGalleryLightbox(uploadImgGallery, uIdx >= 0 ? uIdx : 0);
          tb.appendChild(thumb);
          row.appendChild(tb);
        } else {
          const ico = document.createElement('div');
          ico.className = 'hub-file-ico';
          ico.innerHTML = fileIcon(false, fname);
          row.appendChild(ico);
          row.style.cursor = 'pointer';
          row.onclick = openSingleUploadModal;
        }
        const det = document.createElement('div');
        det.className = 'file-details';
        const fn = document.createElement('div');
        fn.className = 'file-name';
        fn.innerText = fname;
        const meta = document.createElement('div');
        meta.className = 'file-meta';
        meta.dataset.role = 'meta';
        const pbg = document.createElement('div');
        pbg.className = 'progress-bar-bg hidden';
        pbg.dataset.role = 'barwrap';
        const pf = document.createElement('div');
        pf.className = 'progress-bar-fill';
        pf.dataset.role = 'bar';
        pbg.appendChild(pf);
        det.append(fn, meta, pbg);
        row.appendChild(det);

        const sideActs = document.createElement('div');
        sideActs.className = 'hub-side-acts';
        if (u.status === 'queued' || u.status === 'uploading' || u.status === 'waiting_approval') {
          if (u.status === 'uploading' || u.status === 'queued') {
            sideActs.appendChild(buildSideCircleBtn({
              icon: ICO.pause,
              title: t.pauseBtn,
              onClick: () => g.pauseUpload && g.pauseUpload(u),
            }));
          }
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancel,
            danger: true,
            onClick: () => g.cancelUpload && g.cancelUpload(u),
          }));
        } else if (u.status === 'paused') {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.play,
            title: t.resumeBtn,
            onClick: () => g.resumeUpload && g.resumeUpload(u),
          }));
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.dismiss,
            title: t.cancel,
            danger: true,
            onClick: () => g.cancelUpload && g.cancelUpload(u),
          }));
        } else if (u.status === 'canceled' || u.status === 'error') {
          sideActs.appendChild(buildSideCircleBtn({
            icon: ICO.arrow_clockwise,
            title: gt.retryBtn || 'Retry',
            onClick: () => g.retryUpload && g.retryUpload(u),
          }));
        }
        sideActs.appendChild(buildSideCircleBtn({
          icon: ICO.more_horizontal,
          title: t.fileDetailTip,
          ariaLabel: t.fileDetailTip + ': ' + fname,
          onClick: openSingleUploadModal,
        }));
        if (sideActs.childElementCount > 0) wrap.append(row, sideActs);
        else wrap.appendChild(row);
        syncHostUploadRow(wrap, u);
        feed.appendChild(wrap);
      }
      _applyRowGap();
    });
    feed._renderedEnvSig = envSig;
    feed._renderedKeys = entryKeys;
    feed._prevHostTs = prevHostTs;
    feed._prevHostMine = prevHostMine;
    if (shouldScroll) feed.scrollTop = feed.scrollHeight;
    else feed.scrollTop = prevTop;
  }

  function syncMobileViewport(){
    const root = document.documentElement;
    if (window.innerWidth > 767) {
      root.style.removeProperty('--app-h');
      return;
    }
    const vv = window.visualViewport;
    const h = vv ? vv.height : window.innerHeight;
    if (h > 0) root.style.setProperty('--app-h', Math.round(h) + 'px');
    if (vv && vv.offsetTop) window.scrollTo(0, 0);
  }

  function setupAutoGrowTextarea(ta, feedId, onSend){
    ta.rows = 1;
    const resize = () => {
      const feed = document.getElementById(feedId);
      const pinned = feed ? (feed.scrollHeight - feed.scrollTop - feed.clientHeight <= 28) : false;
      if (!ta.value) {
        ta.style.height = '';
        ta.style.overflowY = 'hidden';
      } else {
        ta.style.height = 'auto';
        const maxH = parseFloat(getComputedStyle(ta).maxHeight) || 148;
        const nextH = Math.min(ta.scrollHeight, maxH);
        ta.style.height = nextH + 'px';
        ta.style.overflowY = ta.scrollHeight > maxH ? 'auto' : 'hidden';
      }
      if (pinned && feed) feed.scrollTop = feed.scrollHeight;
    };
    ta.addEventListener('input', resize);
    ta.addEventListener('focus', () => {
      syncMobileViewport();
      setTimeout(() => {
        syncMobileViewport();
        const feed = document.getElementById(feedId);
        if (feed) feed.scrollTop = feed.scrollHeight;
      }, 120);
    });
    ta.addEventListener('keydown', (e) => {
      if (e.isComposing) return;
      if (e.key === 'Enter' && !e.shiftKey && !isTouchLike()) {
        e.preventDefault();
        onSend();
      }
    });
    resize();
    return () => { ta.value = ''; resize(); };
  }

  function buildComposerErrBar(){
    const bar = document.createElement('div');
    bar.id = 'hubComposerErr';
    bar.className = 'hub-composer-err hidden';
    bar.setAttribute('role', 'alert');
    bar.setAttribute('aria-live', 'assertive');
    const txt = document.createElement('span');
    txt.id = 'hubComposerErrText';
    const cls = document.createElement('button');
    cls.type = 'button';
    cls.className = 'hub-icon-mini';
    cls.innerHTML = ICO.dismiss;
    cls.onclick = () => showComposerError('');
    bar.append(txt, cls);
    return bar;
  }

  function renderHostSection(forceShell){
    const sec = document.getElementById('peerSection');
    if (!sec || st.selected !== 'host') return;
    const g = window.ZclGuest;
    const hs = (g && g.getHostState) ? g.getHostState() : { files: [], texts: [], uploads: [], scope: 'both', expired: false, connLost: false };
    const scope = hs.scope || 'both';
    const t = tr();
    const needsShell = forceShell || st.renderedHostScope !== scope || !document.getElementById('hubHostFeed');
    if (needsShell) {
      st.renderedHostScope = scope;
      st._hostFeedSig = '';
      sec.innerHTML = '';

      const exp = document.createElement('div');
      exp.id = 'hubHostBanner';
      exp.className = 'hub-host-bar hidden';
      sec.appendChild(exp);

      const gx = document.createElement('div');
      gx.id = 'hubGlobalTransferBar';
      gx.className = 'hub-global-xfer hidden';
      const gxRow = document.createElement('div');
      gxRow.className = 'hub-global-xfer-row';
      const gxMeta = document.createElement('span');
      gxMeta.id = 'hubGlobalXferMeta';
      gxMeta.className = 'hub-global-xfer-meta';
      const gxActs = document.createElement('div');
      gxActs.id = 'hubGlobalXferActs';
      gxActs.className = 'file-actions';
      gxRow.append(gxMeta, gxActs);
      const gxPbg = document.createElement('div');
      gxPbg.className = 'progress-bar-bg';
      const gxFill = document.createElement('div');
      gxFill.id = 'hubGlobalXferFill';
      gxFill.className = 'progress-bar-fill';
      gxPbg.appendChild(gxFill);
      gx.append(gxRow, gxPbg);
      sec.appendChild(gx);

      const zipBar = document.createElement('div');
      zipBar.id = 'hubHostZipBar';
      zipBar.className = 'hub-host-bar hidden';
      const zipCnt = document.createElement('span');
      zipCnt.id = 'hubHostZipCnt';
      const filterInp = document.createElement('input');
      filterInp.id = 'hubFileFilter';
      filterInp.type = 'search';
      filterInp.className = 'hub-filter-input';
      filterInp.placeholder = t.filterPh;
      filterInp.value = st.fileFilter || '';
      filterInp.oninput = () => {
        st.fileFilter = filterInp.value;
        if (g && g.getHostState) renderHostFeed(g.getHostState());
      };
      const zipActs = document.createElement('div');
      zipActs.className = 'file-actions';
      const zipSelBtn = document.createElement('a');
      zipSelBtn.id = 'hubHostZipSelBtn';
      zipSelBtn.className = 'btn-action hidden';
      const zipBtn = document.createElement('a');
      zipBtn.id = 'hubHostZipBtn';
      zipBtn.className = 'btn-mini';
      zipActs.append(zipSelBtn, zipBtn);
      zipBar.append(zipCnt, filterInp, zipActs);
      sec.appendChild(zipBar);

      const feed = document.createElement('div');
      feed.className = 'hub-feed';
      feed.id = 'hubHostFeed';
      sec.appendChild(feed);

      if (scope !== 'send_only') {
        sec.appendChild(buildComposerErrBar());
        const comp = document.createElement('div');
        comp.className = 'hub-composer';

        const tray = document.createElement('div');
        tray.id = 'hubStagingTray';
        tray.className = 'hub-staging-tray hidden';

        const compRow = document.createElement('div');
        compRow.className = 'hub-composer-row';

        const attFile = document.createElement('button');
        attFile.type = 'button';
        attFile.className = 'hub-attach-btn';
        attFile.title = t.attachTip;
        attFile.setAttribute('aria-label', t.attachTip);
        attFile.innerHTML = ICO.attach;
        attFile.onclick = () => g && g.openFilePicker && g.openFilePicker();

        const attDir = document.createElement('button');
        attDir.type = 'button';
        attDir.id = 'btnHostFolder';
        attDir.className = 'hub-attach-btn';
        attDir.title = t.folderTip;
        attDir.setAttribute('aria-label', t.folderTip);
        attDir.innerHTML = ICO.folder;
        attDir.onclick = () => g && g.openFolderPicker && g.openFolderPicker();

        const attCam = document.createElement('button');
        attCam.type = 'button';
        attCam.id = 'btnHostCamera';
        attCam.className = 'hub-attach-btn';
        attCam.title = t.cameraTip;
        attCam.setAttribute('aria-label', t.cameraTip);
        attCam.innerHTML = ICO_CAMERA;
        attCam.onclick = () => g && g.openCameraPicker && g.openCameraPicker();

        const msgInp = document.createElement('textarea');
        msgInp.id = 'hubHostMsgInput';
        msgInp.placeholder = scope === 'drop_only' ? t.msgPhDropOnly : t.msgPh;

        const attClip = document.createElement('button');
        attClip.type = 'button';
        attClip.id = 'btnHostPasteClip';
        attClip.className = 'hub-attach-btn';
        attClip.title = t.pasteClipTip;
        attClip.setAttribute('aria-label', t.pasteClipTip);
        attClip.innerHTML = ICO_CLIP;
        attClip.onclick = () => pasteClipboardFor('host', msgInp);

        const sendBtn = document.createElement('button');
        sendBtn.type = 'button';
        sendBtn.id = 'hubHostSendBtn';
        sendBtn.className = 'btn-action';
        sendBtn.innerText = t.sendMsg;
        sendBtn.disabled = !!hs.expired;

        let resetInput = () => { msgInp.value = ''; };
        const doSendHost = async () => {
          const staged = takeStagedFiles('host');
          const val = msgInp.value.trim();
          if (staged.length && g && g.uploadFiles) {
            g.uploadFiles(staged);
          }
          if (!val || !g || !g.sendHostText) return;
          showComposerError('');
          st._forceHostScroll = true;
          const res = await g.sendHostText(val);
          if (res && res.ok) {
            resetInput();
            requestAnimationFrame(() => {
              const f = document.getElementById('hubHostFeed');
              if (f) f.scrollTop = f.scrollHeight;
            });
          } else {
            st._forceHostScroll = false;
            showComposerError((res && res.error) || t.errMsg);
          }
        };
        resetInput = setupAutoGrowTextarea(msgInp, 'hubHostFeed', doSendHost);
        sendBtn.onclick = doSendHost;

        compRow.append(attFile, attDir, attCam, attClip, msgInp, sendBtn);
        comp.append(tray, compRow);
        sec.appendChild(comp);
      }
    }
    const sb = document.getElementById('hubHostSendBtn');
    if (sb) sb.disabled = !!hs.expired;
    refreshCurrentStagingTray();
    renderHostFeed(hs);
  }

  function renderUnpairConfirmBar(peer, t){
    const existing = document.getElementById('hubUnpairConfirmBar');
    if (existing) existing.remove();
    if (!peer || st.confirmUnpairId !== peer.id) return;
    const sec = document.getElementById('peerSection');
    if (!sec) return;
    const bar = document.createElement('div');
    bar.id = 'hubUnpairConfirmBar';
    bar.className = 'hub-host-bar confirm';
    const msg = document.createElement('span');
    msg.innerText = t.confirmUnpair.replace('{name}', peer.name);
    const acts = document.createElement('div');
    acts.className = 'file-actions';
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'btn-mini btn-danger';
    ok.innerText = t.unpair;
    ok.onclick = () => {
      st.confirmUnpairId = '';
      apiPost('/api/peers/unpair', { target_id: peer.id });
    };
    const no = document.createElement('button');
    no.type = 'button';
    no.className = 'btn-mini';
    no.innerText = t.cancel;
    no.onclick = () => { st.confirmUnpairId = ''; renderUnpairConfirmBar(peer, tr()); };
    acts.append(no, ok);
    bar.append(msg, acts);
    sec.prepend(bar);
  }

  function renderPeerSection(forceShell){
    const sec = document.getElementById('peerSection');
    if (!sec || st.selected === 'host') return;
    const t = tr();
    const peer = st.peers.find((p) => p.id === st.selected);
    if (!peer) { selectTarget('host'); return; }
    syncHeader();

    if (!peer.paired) {
      st.renderedPeer = peer.id;
      st.renderedPaired = false;
      st.confirmUnpairId = '';
      sec.innerHTML = '';
      const wrap = document.createElement('div');
      wrap.className = 'hub-pair-wrap';
      const box = document.createElement('div');
      box.className = 'hub-pair-box';
      const av = document.createElement('div');
      av.className = 'hub-av-lg';
      av.innerHTML = deviceIcon(peer.name);
      box.appendChild(av);

      if (peer.pending_in) {
        const msg = document.createElement('div');
        msg.className = 'hub-pair-desc';
        msg.innerText = t.incomingPair.replace('{name}', peer.name);
        const code = document.createElement('div');
        code.className = 'hub-code';
        code.innerText = fmtCode(peer.pending_in.code);
        const row = document.createElement('div');
        row.className = 'btn-row';
        const acc = document.createElement('button');
        acc.type = 'button';
        acc.className = 'btn-action';
        acc.innerText = t.accept;
        acc.onclick = () => { dismissPairToast(peer.id, peer.pending_in.request_id); apiPost('/api/peers/pair-respond', { request_id: peer.pending_in.request_id, accept: true }); };
        const rej = document.createElement('button');
        rej.type = 'button';
        rej.className = 'btn-select-secondary';
        rej.innerText = t.reject;
        rej.onclick = () => { dismissPairToast(peer.id, peer.pending_in.request_id); apiPost('/api/peers/pair-respond', { request_id: peer.pending_in.request_id, accept: false }); };
        row.append(acc, rej);
        box.append(msg, code, row);
      } else if (peer.pending_out) {
        const msg = document.createElement('div');
        msg.className = 'hub-pair-desc';
        msg.innerText = t.waitingCode.replace('{name}', peer.name);
        const code = document.createElement('div');
        code.className = 'hub-code';
        code.innerText = fmtCode(peer.pending_out.code);
        const cancelPair = document.createElement('button');
        cancelPair.type = 'button';
        cancelPair.className = 'btn-select-secondary';
        cancelPair.innerText = t.cancelPairBtn;
        cancelPair.onclick = () => apiPost('/api/peers/pair-cancel', { request_id: peer.pending_out.request_id });
        box.append(msg, code, cancelPair);
      } else {
        const h = document.createElement('div');
        h.className = 'hub-pair-title';
        h.innerText = peer.name;
        const d = document.createElement('div');
        d.className = 'hub-pair-desc';
        d.innerText = t.pairDesc;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-action';
        btn.innerText = t.pairBtn;
        btn.onclick = () => apiPost('/api/peers/pair-request', { target_id: peer.id });
        box.append(h, d, btn);
      }
      wrap.appendChild(box);
      sec.appendChild(wrap);
      return;
    }

    const needsShell = forceShell || st.renderedPeer !== peer.id || st.renderedPaired !== true || !document.getElementById('hubPeerFeed');
    if (needsShell) {
      st.renderedPeer = peer.id;
      st.renderedPaired = true;
      sec.innerHTML = '';

      const inpFile = document.createElement('input');
      inpFile.id = 'hubPeerFilePicker';
      inpFile.type = 'file';
      inpFile.multiple = true;
      inpFile.className = 'hidden';
      inpFile.onchange = () => { const files = Array.from(inpFile.files || []); inpFile.value = ''; if (files.length) stageFilesFor(peer.id, files); };

      const feed = document.createElement('div');
      feed.className = 'hub-feed';
      feed.id = 'hubPeerFeed';

      const comp = document.createElement('div');
      comp.className = 'hub-composer';
      const tray = document.createElement('div');
      tray.id = 'hubStagingTray';
      tray.className = 'hub-staging-tray hidden';
      const compRow = document.createElement('div');
      compRow.className = 'hub-composer-row';
      const att = document.createElement('button');
      att.type = 'button';
      att.className = 'hub-attach-btn';
      att.title = t.attachTip;
      att.setAttribute('aria-label', t.attachTip);
      att.innerHTML = ICO.attach;
      att.onclick = () => inpFile.click();

      const inpGroup = document.createElement('input');
      inpGroup.type = 'file';
      inpGroup.multiple = true;
      inpGroup.className = 'hidden';
      inpGroup.onchange = () => { const files = Array.from(inpGroup.files || []); inpGroup.value = ''; if (files.length) sendFilesToGroup(files); };

      const grpBtn = document.createElement('button');
      grpBtn.type = 'button';
      grpBtn.className = 'hub-attach-btn';
      grpBtn.id = 'hubGroupSendBtn';
      grpBtn.title = t.groupTip;
      grpBtn.setAttribute('aria-label', t.groupTip);
      grpBtn.innerHTML = ICO.share_android;
      grpBtn.onclick = () => inpGroup.click();
      if (st.peers.filter((p) => p.paired && p.online !== false).length < 2) grpBtn.classList.add('hidden');

      const msgInp = document.createElement('textarea');
      msgInp.id = 'hubMsgInput';
      msgInp.placeholder = t.msgPh;

      const clipBtn = document.createElement('button');
      clipBtn.type = 'button';
      clipBtn.id = 'hubPeerPasteClipBtn';
      clipBtn.className = 'hub-attach-btn';
      clipBtn.title = t.pasteClipTip;
      clipBtn.setAttribute('aria-label', t.pasteClipTip);
      clipBtn.innerHTML = ICO_CLIP;
      clipBtn.onclick = () => pasteClipboardFor(peer.id, msgInp);

      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'btn-action';
      sendBtn.innerText = t.sendMsg;

      let resetInput = () => { msgInp.value = ''; };
      const doSendMsg = async () => {
        const staged = takeStagedFiles(peer.id);
        const val = msgInp.value.trim();
        if (staged.length) {
          sendFiles(staged);
        }
        if (!val) return;
        showComposerError('');
        try {
          const r = await apiPost('/api/peers/message', { target_id: peer.id, text: val });
          if (r.ok) { resetInput(); return; }
          let msg = t.errMsg;
          try { const d = await r.json(); if (d && d.error) msg = d.error; } catch (_) {}
          showComposerError(msg);
        } catch (_) {
          showComposerError(t.errMsg);
        }
      };
      resetInput = setupAutoGrowTextarea(msgInp, 'hubPeerFeed', doSendMsg);
      sendBtn.onclick = doSendMsg;

      compRow.append(inpFile, inpGroup, att, grpBtn, clipBtn, msgInp, sendBtn);
      comp.append(tray, compRow);
      sec.append(feed, buildComposerErrBar(), comp);
    }
    refreshCurrentStagingTray();
    renderUnpairConfirmBar(peer, t);
    renderPeerFeed(peer);
  }

  const RELAY_IN_MEMORY_LIMIT = 32 * 1024 * 1024;
  async function materializeRelayBlob(r){
    if (r._blob) return r._blob;
    const f = r.file;
    if (!f || typeof f.arrayBuffer !== 'function' || (f.size || 0) > RELAY_IN_MEMORY_LIMIT) return f;
    try {
      const buf = await f.arrayBuffer();
      const blob = new Blob([buf], { type: f.type || 'application/octet-stream' });
      r._blob = blob;
      return blob;
    } catch (_) { return f; }
  }

  async function startRelayUpload(relayId){
    const r = st.relays[relayId];
    if (!r || !r.file || r.startedUpload) return;
    r.startedUpload = true;
    r.status = 'uploading';
    r.pct = 0;
    updateRelayInDom(relayId);
    if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
    const payload = await (r._blobPromise || materializeRelayBlob(r));
    if (r.status === 'canceled' || r.status === 'error') {
      r._blob = null; r._blobPromise = null;
      return;
    }
    let retried = false;
    const clearRelayMem = () => { r.xhr = null; r._blob = null; r._blobPromise = null; };
    const sendAttempt = () => {
      if (r.status === 'canceled') { clearRelayMem(); return; }
      const xhr = new XMLHttpRequest();
      r.xhr = xhr;
      xhr.timeout = 60000;
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && r.status === 'uploading') {
          r.pct = ev.total > 0 ? Math.round((ev.loaded / ev.total) * 100) : 100;
          updateRelayInDom(relayId);
        }
      };
      xhr.onload = () => {
        clearRelayMem();
        if (xhr.status >= 200 && xhr.status < 300) {
          r.pct = 100;
          if (r.mode === 'buffer' && r.status === 'uploading') r.status = 'ready';
          sfx('done');
        } else if (r.status !== 'error' && r.status !== 'canceled') {
          r.status = 'error';
          try { const d = JSON.parse(xhr.responseText || ''); if (d && d.error) r.reason = d.error; } catch (_) {}
          sfx('err');
        }
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      const onFail = () => {
        r.xhr = null;
        if (r.status !== 'canceled' && !retried && r.mode !== 'stream') {
          retried = true;
          r.pct = 0;
          setTimeout(sendAttempt, 350);
          return;
        }
        clearRelayMem();
        if (r.status !== 'error' && r.status !== 'canceled') { r.status = 'error'; sfx('err'); }
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      xhr.onerror = onFail;
      xhr.ontimeout = onFail;
      xhr.onabort = () => {
        clearRelayMem();
        updateRelayInDom(relayId);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      };
      xhr.open('POST', '/api/relay/upload/' + encodeURIComponent(relayId) + '?token=' + encodeURIComponent(tok()), true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.send(payload);
    };
    sendAttempt();
  }

  function canSendFiles(){
    if (st.selected === 'host') return true;
    return !!st.peers.find((p) => p.id === st.selected && p.paired);
  }

  function prepareRelayBlobs(list){
    let bufSum = 0;
    return list.map((f) => {
      const sz = f.size || 0;
      if (sz <= RELAY_IN_MEMORY_LIMIT && bufSum + sz <= 64 * 1024 * 1024) {
        bufSum += sz;
        return materializeRelayBlob({ file: f });
      }
      return null;
    });
  }

  async function sendFiles(files){
    const list = Array.from(files || []);
    if (!list.length || st.selected === 'host') return;
    const targetId = st.selected;
    const peer = st.peers.find((p) => p.id === targetId);
    if (!peer || !peer.paired) return;
    const preBlobs = prepareRelayBlobs(list);
    const t = tr();
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      let resp;
      try { resp = await apiPost('/api/relay/offer', { target_id: targetId, filename: f.name, size: f.size || 0 }); }
      catch (_) { resp = null; }
      if (!resp || !resp.ok) {
        let reason = t.err;
        if (resp) {
          if (resp.status === 403) reason = t.errDenied;
          else if (resp.status === 507) reason = t.errLimit;
          else if (resp.status === 429 || resp.status === 503) reason = t.errBusy;
        }
        const errId = 'err-' + Date.now() + '-' + i;
        const errRec = {
          uid: 'relay:' + errId, kind: 'relay', relay_id: errId, from_id: st.myId, to_id: targetId,
          filename: f.name, size: f.size || 0, mode: 'buffer', status: 'error', reason, pct: 0,
        };
        st.relays[errId] = errRec;
        pushFeed(targetId, errRec);
        sfx('err');
        renderPeerSection(false);
        continue;
      }
      const d = await resp.json();
      const rec = {
        uid: 'relay:' + d.relay_id, kind: 'relay', relay_id: d.relay_id, from_id: st.myId, to_id: targetId,
        filename: f.name, size: f.size || 0, mode: d.mode, status: d.mode === 'buffer' ? 'uploading' : 'waiting',
        pct: 0, file: f, _blobPromise: preBlobs[i],
      };
      st.relays[d.relay_id] = rec;
      pushFeed(targetId, rec);
      renderPeerSection(false);
      if (d.mode === 'buffer') startRelayUpload(d.relay_id);
    }
  }

  function pickGroupTargets(peers){
    return new Promise((resolve) => {
      const t = tr();
      const prevFocus = document.activeElement;
      const old = document.getElementById('hubGroupPickerModal');
      if (old) { if (typeof old._cleanup === 'function') old._cleanup(); else old.remove(); }
      const bg = document.createElement('div');
      bg.id = 'hubGroupPickerModal';
      bg.className = 'hub-modal-backdrop';
      const box = document.createElement('div');
      box.className = 'hub-modal';
      box.setAttribute('role', 'dialog');
      box.setAttribute('aria-modal', 'true');
      box.setAttribute('aria-labelledby', 'hubGroupPickerTitle');
      const finish = (val) => {
        document.removeEventListener('keydown', onEsc);
        bg.remove();
        if (prevFocus && typeof prevFocus.focus === 'function') prevFocus.focus();
        resolve(val);
      };
      bg._cleanup = () => finish(null);
      const onEsc = (e) => { if (e.key === 'Escape') finish(null); };
      document.addEventListener('keydown', onEsc);
      const hd = document.createElement('div');
      hd.className = 'hub-modal-head';
      const title = document.createElement('span');
      title.id = 'hubGroupPickerTitle';
      title.innerText = t.chooseRecipientsTitle;
      const closeBtn = document.createElement('button');
      closeBtn.type = 'button';
      closeBtn.className = 'btn-mini';
      closeBtn.innerText = t.cancel;
      closeBtn.onclick = () => finish(null);
      hd.append(title, closeBtn);
      const body = document.createElement('div');
      body.className = 'hub-modal-body';
      const checks = [];
      peers.forEach((p) => {
        const row = document.createElement('label');
        row.className = 'hub-tree-row';
        row.style.cursor = 'pointer';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'hub-file-chk';
        cb.checked = true;
        cb.value = p.id;
        checks.push(cb);
        const nm = document.createElement('span');
        nm.className = 'hub-tree-name';
        nm.innerText = p.name || p.id.slice(0, 8);
        row.append(cb, nm);
        body.appendChild(row);
      });
      const foot = document.createElement('div');
      foot.className = 'hub-modal-head';
      foot.style.borderTop = '1px solid var(--border)';
      foot.style.borderBottom = 'none';
      foot.style.justifyContent = 'flex-end';
      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'btn-action';
      sendBtn.innerText = t.sendSelectedBtn;
      sendBtn.onclick = () => {
        const chosen = checks.filter((c) => c.checked).map((c) => c.value);
        finish(chosen);
      };
      foot.appendChild(sendBtn);
      box.append(hd, body, foot);
      bg.appendChild(box);
      bg.onclick = (e) => { if (e.target === bg) finish(null); };
      document.body.appendChild(bg);
      sendBtn.focus();
    });
  }

  async function sendFilesToGroup(files){
    const list = Array.from(files || []);
    if (!list.length) return;
    const onlinePaired = st.peers.filter((p) => p.paired && p.online !== false);
    if (onlinePaired.length < 2) { await sendFiles(list); return; }
    const targets = await pickGroupTargets(onlinePaired);
    if (!targets || targets.length === 0) return;
    if (targets.length === 1) {
      const prevSel = st.selected;
      st.selected = targets[0];
      try { await sendFiles(list); } finally { st.selected = prevSel; }
      return;
    }
    const preBlobs = prepareRelayBlobs(list);
    const t = tr();
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      let resp;
      try { resp = await apiPost('/api/relay/offer-group', { target_ids: targets, filename: f.name, size: f.size || 0 }); }
      catch (_) { resp = null; }
      if (!resp || !resp.ok) { showComposerError(t.errBusy); continue; }
      const d = await resp.json();
      const rec = {
        uid: 'relay:' + d.relay_id, kind: 'relay', relay_id: d.relay_id, group_id: d.group_id,
        from_id: st.myId, to_id: targets[0], to_ids: targets, filename: f.name, size: f.size || 0,
        mode: d.mode, status: d.mode === 'buffer' ? 'uploading' : 'waiting', pct: 0, file: f, _blobPromise: preBlobs[i],
      };
      st.relays[d.relay_id] = rec;
      targets.forEach((tid) => pushFeed(tid, rec));
      renderPeerSection(false);
      if (d.mode === 'buffer') startRelayUpload(d.relay_id);
    }
  }

  async function initFromInfo(data){
    if (!data) return;
    const prevSid = st.sessionId;
    if (data.session_id) st.sessionId = String(data.session_id);
    if (typeof data.hub_enabled === 'boolean') st.hubEnabled = data.hub_enabled;
    if (st.sessionId && st.sessionId !== prevSid) loadFeedsFromSession();
    if (data.device_name) st.hostName = data.device_name;
    if (data.peer_id) st.myId = data.peer_id;
    if (data.peer_name) st.myName = data.peer_name;
    if (Array.isArray(data.peers)) st.peers = st.hubEnabled === false ? [] : data.peers;
    let saved = '';
    try { saved = localStorage.getItem('zcl_peer_name') || ''; } catch (_) {}
    const targetName = saved || guessDeviceName();
    if (st.myId && targetName && st.myName !== targetName && !st._regSent) {
      st._regSent = true;
      const r = await apiPost('/api/peers/register', { name: targetName });
      if (r.ok) { const d = await r.json(); if (d.name) st.myName = d.name; }
    }
    syncHeader();
    renderSidebar();
    if (st.selected === 'host') renderHostSection(false);
    else renderPeerSection(false);
  }

  function onEvent(type, p){
    if (!p) return;
    if (type === 'init') {
      initFromInfo(p);
    } else if (type === 'peers') {
      st.peers = p.peers || [];
      syncPairToastWithPeers();
      syncHeader();
      renderSidebar();
      const gbtn = document.getElementById('hubGroupSendBtn');
      if (gbtn) gbtn.classList.toggle('hidden', st.peers.filter((x) => x.paired && x.online !== false).length < 2);
      if (st.selected !== 'host') renderPeerSection(false);
    } else if (type === 'pair_request') {
      sfx('msg');
      if (st.selected !== p.from_id) {
        st.unread[p.from_id] = (st.unread[p.from_id] || 0) + 1;
        showPairToast(p);
      }
      flashPeer(p.from_id);
      renderSidebar();
      if (st.selected === p.from_id) renderPeerSection(true);
    } else if (type === 'pair_updated') {
      dismissPairToast(p.peer_id || '', p.request_id || '');
      if (p.rejected) {
        const pObj = st.peers.find((x) => x.id === p.peer_id);
        showComposerError(tr().pairRejected.replace('{name}', (pObj && pObj.name) || ''));
      }
      if (st.selected === p.peer_id) renderPeerSection(true);
    } else if (type === 'pair_cancelled' || type === 'pair_expired') {
      dismissPairToast(p.peer_id || p.from_id || '', p.request_id || '');
      if (type === 'pair_expired') showComposerError(tr().pairExpired);
      renderSidebar();
      if (st.selected !== 'host') renderPeerSection(true);
    } else if (type === 'peer_text' && p.item) {
      const m = p.item;
      const other = m.from_id === st.myId ? m.to_id : m.from_id;
      pushFeed(other, { uid: 'txt:' + m.id, kind: 'text', from_id: m.from_id, text: m.text });
      saveFeedsToSession();
      if (m.from_id !== st.myId) {
        sfx('msg');
        if (st.selected !== other) st.unread[other] = (st.unread[other] || 0) + 1;
        flashPeer(other);
      }
      renderSidebar();
      if (st.selected === other) renderPeerSection(false);
    } else if (type === 'relay_group_progress') {
      const r = st.relays[p.relay_id || p.group_id];
      if (r) {
        r.done_count = p.done_count || 0;
        r.total_count = p.total_count || 0;
        r.reason = tr().groupProgress.replace('{done}', String(r.done_count)).replace('{total}', String(r.total_count));
        updateRelayInDom(r.relay_id);
      }
    } else if (type === 'relay_reoffer_request') {
      showComposerError(tr().reofferNotice.replace('{name}', p.from_name || '').replace('{file}', p.filename || ''));
    } else if (type === 'session_warning') {
      st.sessionWarnSec = Number(p.remaining || 120);
      renderSessionWarnBar();
      if (st._sessionTick) clearInterval(st._sessionTick);
      st._sessionTick = setInterval(() => {
        if (st.sessionWarnSec > 0) { st.sessionWarnSec -= 1; renderSessionWarnBar(); }
        else { clearInterval(st._sessionTick); st._sessionTick = null; }
      }, 1000);
    } else if (type === 'session_extended') {
      st.sessionWarnSec = 0;
      if (st._sessionTick) { clearInterval(st._sessionTick); st._sessionTick = null; }
      renderSessionWarnBar();
    } else if (type === 'relay_offer') {
      const other = p.from_id === st.myId ? p.to_id : p.from_id;
      if (!st.relays[p.relay_id]) {
        const rec = {
          uid: 'relay:' + p.relay_id, kind: 'relay', relay_id: p.relay_id, group_id: p.group_id || null,
          from_id: p.from_id, to_id: p.to_id, to_ids: p.to_ids || null, filename: p.filename, size: p.size,
          mode: p.mode, status: 'waiting', pct: 0,
        };
        st.relays[p.relay_id] = rec;
        pushFeed(other, rec);
        if (p.from_id === st.myId && Array.isArray(p.to_ids)) p.to_ids.forEach((tid) => pushFeed(tid, rec));
        if (p.from_id !== st.myId) {
          sfx('msg');
          if (st.selected !== other) st.unread[other] = (st.unread[other] || 0) + 1;
          flashPeer(other);
        }
        renderSidebar();
        if (st.selected === other) renderPeerSection(false);
      }
    } else if (type === 'relay_ready') {
      const r = st.relays[p.relay_id];
      if (r) {
        if (r.mode === 'stream' && r.from_id === st.myId) startRelayUpload(p.relay_id);
        if (r.mode === 'buffer') r.status = 'ready';
        updateRelayInDom(p.relay_id);
      }
    } else if (type === 'relay_done') {
      const r = st.relays[p.relay_id];
      if (r) { r.status = 'done'; r.pct = 100; sfx('done'); updateRelayInDom(p.relay_id); if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake(); }
    } else if (type === 'relay_error') {
      const r = st.relays[p.relay_id];
      if (r) {
        r.status = 'error';
        r.reoffer_available = !!p.reoffer_available;
        r.reason = p.error_code === 'slow_connection' ? tr().slowConnErr : (p.reason || '');
        sfx('err');
        updateRelayInDom(p.relay_id);
        if (window.ZclGuest && window.ZclGuest.syncKeepAwake) window.ZclGuest.syncKeepAwake();
      }
    }
  }

  function syncDocTitle(){
    const g = window.ZclGuest;
    const lng = (g && g.getLang && g.getLang()) || 'vi';
    document.title = lng === 'vi' ? 'ZCL Teleport - Chuyển file nội bộ' : 'ZCL Teleport - Local File Transfer';
  }

  window.addEventListener('pagehide', () => {
    KeepAwake.release();
    Object.values(st.thumbUrls).forEach((url) => { try { URL.revokeObjectURL(url); } catch (_) {} });
    st.thumbUrls = {};
    Object.values(st.stagedFiles).forEach((list) => {
      (list || []).forEach((it) => { if (it.url) { try { URL.revokeObjectURL(it.url); } catch (_) {} } });
    });
    st.stagedFiles = {};
  });

  /* --- Giữ sáng màn hình đa tầng (Wake Lock API + Canvas Video cho HTTP LAN) & Chạy nền --- */
  let keepAwakeEnabled = true;
  try { keepAwakeEnabled = localStorage.getItem('zcl_keep_awake') !== '0'; } catch (_) {}
  let bgModeEnabled = true;
  try { bgModeEnabled = localStorage.getItem('zcl_bg_mode') !== '0'; } catch (_) {}

  const KeepAwake = (() => {
    let wakeLock = null, videoEl = null, videoStream = null, canvasTimer = null;
    let audioEl = null, audioUrl = '', active = false, bgAudioActive = false, bgWorker = null;

    function hasActive() {
      const g = window.ZclGuest;
      return !!(g && g.hasActiveTransfers && g.hasActiveTransfers());
    }
    function makeSilentWavUrl() {
      if (audioUrl) return audioUrl;
      const sr = 8000, n = 8000, buf = new ArrayBuffer(44 + n), v = new DataView(buf);
      const ws = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      ws(0, 'RIFF'); v.setUint32(4, 36 + n, true); ws(8, 'WAVE');
      ws(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
      v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, sr, true);
      v.setUint16(32, 1, true); v.setUint16(34, 8, true);
      ws(36, 'data'); v.setUint32(40, n, true);
      new Uint8Array(buf, 44).fill(128);
      audioUrl = URL.createObjectURL(new Blob([buf], { type: 'audio/wav' }));
      return audioUrl;
    }
    function startVideoFallback() {
      if (videoEl && !videoEl.paused) return true;
      try {
        const c = document.createElement('canvas'); c.width = 16; c.height = 16;
        const ctx = c.getContext('2d');
        if (!ctx || typeof c.captureStream !== 'function') return false;
        let tick = 0;
        const draw = () => { ctx.fillStyle = (tick++ % 2 === 0) ? '#000000' : '#010101'; ctx.fillRect(0, 0, 16, 16); };
        draw();
        videoStream = c.captureStream(1);
        videoEl = document.createElement('video');
        videoEl.muted = true; videoEl.playsInline = true; videoEl.loop = true;
        videoEl.setAttribute('playsinline', ''); videoEl.setAttribute('muted', '');
        videoEl.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0.001;pointer-events:none;bottom:0;right:0;z-index:-1;';
        videoEl.srcObject = videoStream;
        document.body.appendChild(videoEl);
        canvasTimer = setInterval(draw, 1000);
        const p = videoEl.play(); if (p && p.catch) p.catch(() => {});
        return true;
      } catch (_) { return false; }
    }
    function stopVideoFallback() {
      if (canvasTimer) { clearInterval(canvasTimer); canvasTimer = null; }
      if (videoEl) { try { videoEl.pause(); videoEl.srcObject = null; videoEl.remove(); } catch (_) {} videoEl = null; }
      if (videoStream) { try { videoStream.getTracks().forEach((tr) => tr.stop()); } catch (_) {} videoStream = null; }
    }
    function startBgAudio() {
      if (!bgModeEnabled || bgAudioActive) return;
      try {
        if (!audioEl) {
          audioEl = document.createElement('audio');
          audioEl.loop = true; audioEl.volume = 0.001;
          audioEl.setAttribute('playsinline', ''); audioEl.src = makeSilentWavUrl();
        }
        const p = audioEl.play();
        if (p && p.then) p.then(() => { bgAudioActive = true; updateMediaSession(); }).catch(() => {});
        else { bgAudioActive = true; updateMediaSession(); }
      } catch (_) {}
    }
    function stopBgAudio() {
      bgAudioActive = false;
      if (audioEl) { try { audioEl.pause(); } catch (_) {} }
      if ('mediaSession' in navigator) { try { navigator.mediaSession.playbackState = 'none'; } catch (_) {} }
    }
    function ensureWorker() {
      if (bgWorker || typeof Worker === 'undefined') return;
      try {
        const code = 'let t=setInterval(()=>postMessage("tick"),1000);onmessage=(e)=>{if(e.data==="stop"){clearInterval(t);close();}};';
        const u = URL.createObjectURL(new Blob([code], { type: 'application/javascript' }));
        bgWorker = new Worker(u); URL.revokeObjectURL(u);
        bgWorker.onmessage = () => {
          const g = window.ZclGuest;
          if (!g) return;
          if (hasActive()) {
            if (g.processUploadQueue) g.processUploadQueue();
            if (document.hidden && g.syncDocTitleAndMedia) g.syncDocTitleAndMedia();
          }
          const hs = g.getHostState ? g.getHostState() : null;
          if (hs && !hs.expired && hs.lastSseActivityAt && (Date.now() - hs.lastSseActivityAt) > 45000) {
            if (g.reconnectEvents) g.reconnectEvents();
          }
        };
      } catch (_) {}
    }
    function stopWorker() {
      if (!bgWorker) return;
      try { bgWorker.postMessage('stop'); bgWorker.terminate(); } catch (_) {}
      bgWorker = null;
    }
    function renderPill() {
      const pill = document.getElementById('awakePill');
      const lbl = document.getElementById('awakePillLabel');
      const g = window.ZclGuest;
      const gt = (g && g.i18n) ? g.i18n() : {};
      if (!pill) return;
      if (lbl) lbl.innerText = gt.keepAwakeActive || 'Awake';
      pill.classList.toggle('hidden', !active);
    }
    async function acquire() {
      if (!keepAwakeEnabled && !bgModeEnabled) { release(); return; }
      if (bgModeEnabled) { ensureWorker(); startBgAudio(); }
      if (!keepAwakeEnabled) { active = false; renderPill(); return; }
      let locked = false;
      if (navigator.wakeLock && typeof navigator.wakeLock.request === 'function') {
        try {
          if (!wakeLock || wakeLock.released) {
            wakeLock = await navigator.wakeLock.request('screen');
            wakeLock.addEventListener('release', () => {
              if (active && keepAwakeEnabled && hasActive() && document.visibilityState === 'visible') acquire();
            });
          }
          locked = true;
        } catch (_) { locked = false; }
      }
      if (!locked) locked = startVideoFallback();
      active = !!locked;
      renderPill();
    }
    function release() {
      active = false;
      if (wakeLock) { const wl = wakeLock; wakeLock = null; try { wl.release().catch(() => {}); } catch (_) {} }
      stopVideoFallback(); stopBgAudio(); stopWorker(); renderPill();
    }
    function updateMediaSession() {
      if (!('mediaSession' in navigator) || !bgAudioActive) return;
      const g = window.ZclGuest;
      if (!g || !g.getTransferSummary) return;
      try {
        const s = g.getTransferSummary();
        const lng = (g.getLang && g.getLang()) || 'vi';
        const hs = g.getHostState ? g.getHostState() : {};
        const title = s.activeCount > 0
          ? (lng === 'vi'
            ? ('Đang truyền ' + s.activeCount + ' tệp · ' + s.pct + '%' + (s.speedText ? (' · ' + s.speedText) : ''))
            : ('Transferring ' + s.activeCount + ' files · ' + s.pct + '%' + (s.speedText ? (' · ' + s.speedText) : '')))
          : 'ZCL Teleport';
        navigator.mediaSession.metadata = new MediaMetadata({
          title,
          artist: hs.deviceName || st.hostName || 'ZCL Teleport',
          album: 'LAN Transfer',
          artwork: [{ src: '/icon-192.png', sizes: '192x192', type: 'image/png' }],
        });
        navigator.mediaSession.playbackState = s.activeCount > 0 ? 'playing' : 'paused';
      } catch (_) {}
    }
    return {
      sync: () => { if (hasActive()) acquire(); else release(); },
      primeFromGesture: () => { if ((keepAwakeEnabled || bgModeEnabled) && hasActive()) acquire(); },
      updateMediaSession,
      isActive: () => active,
      renderPill,
      release,
    };
  })();

  function updateBgButtons() {
    const g = window.ZclGuest;
    const gt = (g && g.i18n) ? g.i18n() : {};
    const kb = document.getElementById('keepAwakeBtn');
    if (kb) {
      const lbl = keepAwakeEnabled ? (gt.keepAwakeOn || 'Keep awake: On') : (gt.keepAwakeOff || 'Keep awake: Off');
      kb.title = lbl; kb.setAttribute('aria-label', lbl); kb.style.opacity = keepAwakeEnabled ? '1' : '0.55';
      kb.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6"></path><path d="M10 22h4"></path><path d="M12 2a7 7 0 0 0-4 12.74V16h8v-1.26A7 7 0 0 0 12 2z"></path></svg><span class="hdr-menu-label">' + lbl + '</span>';
    }
    const bb = document.getElementById('bgModeBtn');
    if (bb) {
      const lbl = bgModeEnabled ? (gt.bgModeOn || 'Background: On') : (gt.bgModeOff || 'Background: Off');
      bb.title = lbl; bb.setAttribute('aria-label', lbl); bb.style.opacity = bgModeEnabled ? '1' : '0.55';
      bb.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 9 9"></path><polyline points="12 7 12 12 15 14"></polyline><path d="M17 3h4v4"></path></svg><span class="hdr-menu-label">' + lbl + '</span>';
    }
    KeepAwake.renderPill();
  }

  function sendXhrChunk(entry, url, blob, baseOffset) {
    const g = window.ZclGuest;
    return new Promise((resolve) => {
      if (entry.status === 'canceled' || entry.status === 'paused') { resolve({ aborted: true }); return; }
      const xhr = new XMLHttpRequest();
      entry.xhr = xhr;
      xhr.timeout = 60000;
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && entry.status === 'uploading') {
          g.updateEntrySpeed(entry, baseOffset + e.loaded);
          g.updateEntryState(entry, true);
        }
      };
      xhr.onload = () => {
        entry.xhr = null;
        let data = null;
        try { data = JSON.parse(xhr.responseText || ''); } catch (_) {}
        resolve({ status: xhr.status, data, xhr });
      };
      xhr.onerror = () => { entry.xhr = null; resolve({ networkError: true }); };
      xhr.ontimeout = () => { entry.xhr = null; resolve({ networkError: true }); };
      xhr.onabort = () => { entry.xhr = null; resolve({ aborted: true }); };
      xhr.open('POST', url, true);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.send(blob);
    });
  }

  async function uploadFileResumable(entry) {
    const g = window.ZclGuest;
    const gt = g.i18n();
    const hs = g.getHostState();
    const file = entry.file;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const ac = new AbortController();
    entry._abortCtrl = ac;
    if (!entry.uploadId) {
      entry.status = hs.autoAccept ? 'uploading' : 'waiting_approval';
      g.updateEntryState(entry, false);
      try {
        const resp = await fetch('/api/upload/init?token=' + encodeURIComponent(tok()), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: ac.signal,
          body: JSON.stringify({
            name: file.name,
            rel_path: (entry.relPath && entry.relPath.includes('/')) ? entry.relPath : '',
            size: entry.total,
          }),
        });
        if (entry.status === 'canceled' || entry.status === 'paused') return;
        const data = await resp.json().catch(() => null);
        if (!resp.ok || !data || !data.ok) {
          if (resp.status === 410) g.markExpired('one_shot');
          entry.status = 'error';
          entry.lastErr = (data && data.error) || gt.netErr;
          sfx('err');
          g.updateEntryState(entry, false);
          return;
        }
        entry.uploadId = data.upload_id;
        entry.offset = Number(data.offset || 0);
        entry.chunkSize = Number(data.chunk_size || hs.resumableChunkSize || (4 * 1024 * 1024));
        entry.loaded = entry.offset;
        entry.status = 'uploading';
        g.updateEntryState(entry, false);
      } catch (_) {
        if (entry.status === 'canceled' || entry.status === 'paused') return;
        entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
        g.updateEntryState(entry, false);
        return;
      }
    } else {
      entry.status = 'uploading';
      g.updateEntryState(entry, false);
      try {
        const sr = await fetch('/api/upload/status?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { signal: ac.signal });
        if (sr.ok) {
          const sd = await sr.json();
          if (sd && sd.ok) { entry.offset = Number(sd.offset || 0); entry.loaded = entry.offset; }
        } else if (sr.status === 404) {
          entry.uploadId = ''; entry.offset = 0; entry.loaded = 0;
          return uploadFileResumable(entry);
        }
      } catch (_) {}
    }

    let netRetries = 0;
    let conflictRetries = 0;
    while (entry.offset < entry.total) {
      if (entry.status === 'canceled' || entry.status === 'paused') return;
      const end = Math.min(entry.total, entry.offset + entry.chunkSize);
      const url = '/api/upload/chunk?id=' + encodeURIComponent(entry.uploadId) + '&offset=' + entry.offset + '&token=' + encodeURIComponent(tok());
      const res = await sendXhrChunk(entry, url, file.slice(entry.offset, end), entry.offset);
      if (entry.status === 'canceled' || entry.status === 'paused' || res.aborted) return;

      if (res.networkError || (res.status && res.status >= 500)) {
        netRetries++;
        if (netRetries <= 5) {
          await sleep(Math.min(4000, 450 * Math.pow(2, netRetries - 1)));
          if (entry.status === 'canceled' || entry.status === 'paused') return;
          try {
            const sr = await fetch('/api/upload/status?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { signal: ac.signal });
            if (sr.ok) {
              const sd = await sr.json();
              if (sd && sd.ok) { entry.offset = Number(sd.offset || 0); entry.loaded = entry.offset; }
            }
          } catch (_) {}
          continue;
        }
        entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
        g.updateEntryState(entry, false);
        return;
      }
      if (res.status === 409 && res.data && typeof res.data.offset === 'number') {
        conflictRetries++;
        if (conflictRetries > 5) {
          entry.status = 'error';
          entry.lastErr = (res.data && res.data.error) || gt.netErr;
          sfx('err');
          g.updateEntryState(entry, false);
          return;
        }
        entry.offset = res.data.offset; entry.loaded = entry.offset;
        continue;
      }
      if (res.status >= 200 && res.status < 300 && res.data && res.data.ok) {
        netRetries = 0;
        conflictRetries = 0;
        entry.offset = Number(res.data.offset);
        g.updateEntrySpeed(entry, entry.offset);
        g.updateEntryState(entry, true);
        continue;
      }
      if (res.status === 410) g.markExpired('one_shot');
      entry.status = 'error';
      entry.lastErr = (res.data && res.data.error) || g.parseServerError(res.xhr || { status: res.status || 0, responseText: '' });
      sfx('err');
      g.updateEntryState(entry, false);
      return;
    }

    try {
      const fin = await fetch('/api/upload/finish?id=' + encodeURIComponent(entry.uploadId) + '&token=' + encodeURIComponent(tok()), { method: 'POST', signal: ac.signal });
      if (entry.status === 'canceled' || entry.status === 'paused') return;
      const fd = await fin.json().catch(() => null);
      if (fin.ok && fd && fd.ok) {
        entry.loaded = entry.total; entry.status = 'done'; entry.uploadId = ''; entry.eta = '';
        if (!g.hasActiveTransfers()) { sfx('done'); g.notifyTransferDone(); }
      } else {
        if (fin.status === 410) g.markExpired('one_shot');
        entry.status = 'error'; entry.lastErr = (fd && fd.error) || gt.netErr; sfx('err');
      }
    } catch (_) {
      if (entry.status === 'canceled' || entry.status === 'paused') return;
      entry.status = 'error'; entry.lastErr = gt.netErr; sfx('err');
    }
    entry._abortCtrl = null;
    g.updateEntryState(entry, false);
  }

  window.ZclHub = {
    isPeerSelected: () => st.selected !== 'host',
    canSendFiles,
    fileIcon,
    getActiveRelayCount,
    onUploadProgressTick,
    uploadFileResumable,
    syncKeepAwake: () => KeepAwake.sync(),
    primeKeepAwake: () => KeepAwake.primeFromGesture(),
    releaseKeepAwake: () => KeepAwake.release(),
    isKeepAwakeActive: () => KeepAwake.isActive(),
    updateMediaSession: () => KeepAwake.updateMediaSession(),
    updateBgButtons,
    toggleKeepAwake: () => {
      keepAwakeEnabled = !keepAwakeEnabled;
      try { localStorage.setItem('zcl_keep_awake', keepAwakeEnabled ? '1' : '0'); } catch (_) {}
      updateBgButtons(); KeepAwake.sync();
    },
    toggleBgMode: () => {
      bgModeEnabled = !bgModeEnabled;
      try { localStorage.setItem('zcl_bg_mode', bgModeEnabled ? '1' : '0'); } catch (_) {}
      updateBgButtons(); KeepAwake.sync();
    },
    toggleDrawer,
    closeDrawer,
    sendFiles,
    stageHostFiles: (files) => stageFilesFor('host', files),
    stagePeerFiles: (files) => { if (st.selected && st.selected !== 'host') stageFilesFor(st.selected, files); },
    initFromInfo,
    onHostUpdate: () => {
      syncHeader();
      renderSidebar();
      if (st.selected === 'host') renderHostSection(false);
    },
    onEvent,
    requestUnpair: () => {
      if (st.selected === 'host') return;
      const peer = st.peers.find((p) => p.id === st.selected);
      if (!peer || !peer.paired) return;
      st.confirmUnpairId = st.confirmUnpairId === peer.id ? '' : peer.id;
      renderUnpairConfirmBar(peer, tr());
    },
    unpairSelected: () => { if (st.selected !== 'host') apiPost('/api/peers/unpair', { target_id: st.selected }); },
    onLangChange: () => { syncDocTitle(); updateBgButtons(); syncHeader(); renderSidebar(true); if (st.selected === 'host') renderHostSection(true); else renderPeerSection(true); }
  };
  updateBgButtons();
  syncDocTitle();
  selectTarget(st.selected || 'host');
  if (window._zclLastInfo) initFromInfo(window._zclLastInfo);
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', syncMobileViewport);
    window.visualViewport.addEventListener('scroll', syncMobileViewport);
  }
  let lastCompactVp = window.innerWidth < 768;
  window.addEventListener('resize', () => {
    syncMobileViewport();
    const nowCompact = window.innerWidth < 768;
    if (nowCompact !== lastCompactVp) {
      lastCompactVp = nowCompact;
      if (st.selected === 'host' && window.ZclGuest && window.ZclGuest.getHostState) {
        renderHostFeed(window.ZclGuest.getHostState());
      }
    }
  });
  syncMobileViewport();
  let scrollArmed = false;
  setTimeout(() => { scrollArmed = true; }, 450);
  const scrollTimers = new WeakMap();
  document.addEventListener('scroll', (ev) => {
    if (!scrollArmed) return;
    const el = ev.target && ev.target.nodeType === 1 ? ev.target : document.documentElement;
    if (!el || !el.classList) return;
    el.classList.add('is-scrolling');
    const prev = scrollTimers.get(el);
    if (prev) clearTimeout(prev);
    scrollTimers.set(el, setTimeout(() => {
      el.classList.remove('is-scrolling');
      scrollTimers.delete(el);
    }, 900));
  }, { capture: true, passive: true });
})();
