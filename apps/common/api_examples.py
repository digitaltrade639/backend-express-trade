"""Example responses shown in the API docs (Swagger UI), keyed by "METHOD /path/{param}/" then status code.

Real responses captured from the running API, anonymised, in the common response format
(see apps/common/api.py). tests/common/test_api_contract.py calls the
endpoints and fails if a response no longer has the structure shown here, so these cannot drift.
"""

EXAMPLES = {'GET /api/v1/categories/': {'200': {'categories': {'summary': 'Top-level categories with their '
                                                               'subcategories',
                                                    'value': {'status': 'success',
                                                              'message': 'Categories retrieved.',
                                                              'data': [{'id': 1,
                                                                        'name': 'Lighting',
                                                                        'slug': 'lighting',
                                                                        'image': None,
                                                                        'description': '<p>Lighting for '
                                                                                       'homes, offices and '
                                                                                       'hospitality.</p>',
                                                                        'seo_title': '',
                                                                        'seo_description': '',
                                                                        'header_images': [{'id': 1, 'image': 'https://api.example.com/media/categories/banners/banner.webp', 'alt': 'Lighting', 'order': 0}],
                                                                        'footer_images': [],
                                                                        'children': [{'id': 8,
                                                                                      'name': 'Pendant '
                                                                                              'Lights',
                                                                                      'slug': 'pendant-lights',
                                                                                      'image': None,
                                                                                      'description': ''}]},
                                                                       {'id': 2,
                                                                        'name': 'Decorative Lighting',
                                                                        'slug': 'decorative-lighting',
                                                                        'image': None,
                                                                        'description': '',
                                                                        'seo_title': '',
                                                                        'seo_description': '',
                                                                        'header_images': [],
                                                                        'footer_images': [],
                                                                        'children': []},
                                                                       {'id': 3,
                                                                        'name': 'Ceiling Fans',
                                                                        'slug': 'ceiling-fans',
                                                                        'image': None,
                                                                        'description': '',
                                                                        'seo_title': '',
                                                                        'seo_description': '',
                                                                        'header_images': [],
                                                                        'footer_images': [],
                                                                        'children': []}]}}}},
 'GET /api/v1/categories/{slug}/': {'200': {'category': {'summary': 'One category',
                                                         'value': {'status': 'success',
                                                                   'message': 'Category retrieved.',
                                                                   'data': {'id': 1,
                                                                            'name': 'Lighting',
                                                                            'slug': 'lighting',
                                                                            'image': None,
                                                                            'description': '<p>Lighting for '
                                                                                           'homes, offices '
                                                                                           'and '
                                                                                           'hospitality.</p>',
                                                                            'seo_title': '',
                                                                            'seo_description': '',
                                                                            'header_images': [{'id': 1, 'image': 'https://api.example.com/media/categories/banners/banner.webp', 'alt': 'Lighting', 'order': 0}],
                                                                            'footer_images': [],
                                                                            'children': [{'id': 8,
                                                                                          'name': 'Pendant '
                                                                                                  'Lights',
                                                                                          'slug': 'pendant-lights',
                                                                                          'image': None,
                                                                                          'description': ''}]}}}},
                                    '404': {'not_found': {'summary': 'Unknown or inactive category',
                                                          'value': {'status': 'error',
                                                                    'message': 'No Category matches the '
                                                                               'given query.',
                                                                    'errors': None}}}},
 'GET /api/v1/products/': {'200': {'page_of_products': {'summary': 'A page of published products (cards)',
                                                        'value': {'status': 'success',
                                                                  'message': 'Products retrieved.',
                                                                  'data': {'count': 3,
                                                                           'next': None,
                                                                           'previous': None,
                                                                           'results': [{'id': 8,
                                                                                        'name': 'Modern Ring '
                                                                                                'LED Pendant '
                                                                                                'Light',
                                                                                        'slug': 'modern-ring-led-pendant-light',
                                                                                        'short_description': 'A '
                                                                                                             'stylish '
                                                                                                             'and '
                                                                                                             'contemporary '
                                                                                                             'LED '
                                                                                                             'pendant '
                                                                                                             'light.',
                                                                                        'category': 'Pendant '
                                                                                                    'Lights',
                                                                                        'category_slug': 'pendant-lights',
                                                                                        'sub_category': None,
                                                                                        'sub_category_slug': None,
                                                                                        'brand': None,
                                                                                        'brand_slug': None,
                                                                                        'vertical': 'main',
                                                                                        'is_ambiance': False,
                                                                                        'is_featured': True,
                                                                                        'primary_image': 'https://api.example.com/media/products/thumbs/photo.webp', 'pdf_match': None, 'youtubeUrl': ''},
                                                                                       {'id': 9,
                                                                                        'name': 'Amber Glass '
                                                                                                'Pendant',
                                                                                        'slug': 'amber-glass-pendant',
                                                                                        'short_description': 'Hand-blown '
                                                                                                             'amber '
                                                                                                             'glass.',
                                                                                        'category': 'Pendant '
                                                                                                    'Lights',
                                                                                        'category_slug': 'pendant-lights',
                                                                                        'sub_category': None,
                                                                                        'sub_category_slug': None,
                                                                                        'brand': None,
                                                                                        'brand_slug': None,
                                                                                        'vertical': 'ambiance',
                                                                                        'is_ambiance': True,
                                                                                        'is_featured': False,
                                                                                        'primary_image': None, 'pdf_match': None, 'youtubeUrl': ''},
                                                                                       {'id': 10,
                                                                                        'name': 'Smart '
                                                                                                'Ceiling Fan',
                                                                                        'slug': 'smart-ceiling-fan',
                                                                                        'short_description': 'BLDC '
                                                                                                             'fan '
                                                                                                             'with '
                                                                                                             'remote.',
                                                                                        'category': 'Ceiling '
                                                                                                    'Fans',
                                                                                        'category_slug': 'ceiling-fans',
                                                                                        'sub_category': None,
                                                                                        'sub_category_slug': None,
                                                                                        'brand': None,
                                                                                        'brand_slug': None,
                                                                                        'vertical': 'main',
                                                                                        'is_ambiance': False,
                                                                                        'is_featured': False,
                                                                                        'primary_image': None, 'pdf_match': None, 'youtubeUrl': ''}]}}}},
                           '404': {'invalid_page': {'summary': 'Page number out of range',
                                                    'value': {'status': 'error',
                                                              'message': 'Invalid page.',
                                                              'errors': None}}}},
 'GET /api/v1/products/{slug}/': {'200': {'product': {'summary': 'Full product with images, specs, variants, '
                                                                 'documents and related products',
                                                      'value': {'status': 'success',
                                                                'message': 'Product retrieved.',
                                                                'data': {'id': 8,
                                                                         'name': 'Modern Ring LED Pendant '
                                                                                 'Light',
                                                                         'slug': 'modern-ring-led-pendant-light',
                                                                         'short_description': 'A stylish and '
                                                                                              'contemporary '
                                                                                              'LED pendant '
                                                                                              'light.',
                                                                         'category': 'Pendant Lights',
                                                                         'category_slug': 'pendant-lights',
                                                                         'sub_category': None,
                                                                         'sub_category_slug': None,
                                                                         'brand': None,
                                                                         'brand_slug': None,
                                                                         'vertical': 'main',
                                                                         'is_ambiance': False,
                                                                         'is_featured': True,
                                                                         'primary_image': 'https://api.example.com/media/products/thumbs/photo.webp', 'pdf_match': None, 'youtubeUrl': 'https://youtu.be/VIDEO_ID',
                                                                         'description': '<p>The '
                                                                                        '<strong>Modern Ring '
                                                                                        'LED Pendant '
                                                                                        'Light</strong> '
                                                                                        'combines '
                                                                                        'contemporary design '
                                                                                        'with '
                                                                                        'high-performance '
                                                                                        'lighting.</p>',
                                                                         'key_features': ['Modern and '
                                                                                          'elegant ring '
                                                                                          'design',
                                                                                          'Energy-efficient '
                                                                                          'LED technology',
                                                                                          'Easy ceiling '
                                                                                          'installation'],
                                                                         'seo_title': 'Modern Ring LED '
                                                                                      'Pendant Light | '
                                                                                      'Express Tradecom',
                                                                         'seo_description': 'Energy-efficient '
                                                                                            'ring pendant '
                                                                                            'light for homes '
                                                                                            'and offices.',
                                                                         'youtube_url': 'https://youtu.be/VIDEO_ID',
                                                                         'images': [{'id': 3,
                                                                                     'image': 'https://api.example.com/media/products/photo.webp',
                                                                                     'thumbnail': 'https://api.example.com/media/products/thumbs/photo.webp',
                                                                                     'alt': 'Modern Ring LED '
                                                                                            'Pendant Light',
                                                                                     'is_primary': True},
                                                                                    {'id': 4,
                                                                                     'image': 'https://api.example.com/media/products/photo.webp',
                                                                                     'thumbnail': 'https://api.example.com/media/products/thumbs/photo.webp',
                                                                                     'alt': 'Modern Ring LED '
                                                                                            'Pendant Light',
                                                                                     'is_primary': False}],
                                                                         'specs': [{'group': 'Physical',
                                                                                    'key': 'Material',
                                                                                    'value': 'Aluminium + '
                                                                                             'Acrylic'},
                                                                                   {'group': 'Electrical',
                                                                                    'key': 'Wattage',
                                                                                    'value': '36W'}],
                                                                         'variants': [{'id': 2,
                                                                                       'name': 'Warm white '
                                                                                               '36W',
                                                                                       'sku': 'MRP-36-WW',
                                                                                       'attributes': {'wattage': '36W',
                                                                                                      'colour_temperature': '3000K'}}],
                                                                         'documents': [{'id': 2,
                                                                                        'title': 'Datasheet',
                                                                                        'file': 'https://api.example.com/media/product_docs/sheet_cr34woO.pdf',
                                                                                        'doc_type': 'datasheet', 'orientation': 'vertical',
                                                                                        'html': '<section class="pdf-page" data-page="1"><p>Rated IP65.</p><img src="/media/product_docs/html/2/p1-1.webp" alt="Page 1 image" loading="lazy"></section>'}],
                                                                         'related_products': [{'id': 9,
                                                                                               'name': 'Amber '
                                                                                                       'Glass '
                                                                                                       'Pendant',
                                                                                               'slug': 'amber-glass-pendant',
                                                                                               'short_description': 'Hand-blown '
                                                                                                                    'amber '
                                                                                                                    'glass.',
                                                                                               'category': 'Pendant '
                                                                                                           'Lights',
                                                                                               'category_slug': 'pendant-lights',
                                                                                               'sub_category': None,
                                                                                               'sub_category_slug': None,
                                                                                               'brand': None,
                                                                                               'brand_slug': None,
                                                                                               'vertical': 'ambiance',
                                                                                               'is_ambiance': True,
                                                                                               'is_featured': False,
                                                                                               'primary_image': None, 'pdf_match': None, 'youtubeUrl': ''}]}}}},
                                  '404': {'not_found': {'summary': 'Unknown or unpublished product',
                                                        'value': {'status': 'error',
                                                                  'message': 'No Product matches the given '
                                                                             'query.',
                                                                  'errors': None}}}},
 'GET /api/v1/banners/': {'200': {'banners': {'summary': 'Active homepage hero slides, in order',
                                              'value': {'status': 'success',
                                                        'message': 'Banners retrieved.',
                                                        'data': [{'id': 2,
                                                                  'title': 'Modern Solutions for Brighter '
                                                                           'Spaces',
                                                                  'subtitle': 'Lighting, fans and home '
                                                                              'automation',
                                                                  'image_desktop': 'https://api.example.com/media/banners/photo.webp',
                                                                  'image_mobile': 'https://api.example.com/media/banners/photo.webp',
                                                                  'alt': 'Modern living room with pendant '
                                                                         'lights',
                                                                  'button_label': 'Explore Products',
                                                                  'link_url': '/products',
                                                                  'is_ambiance': False}]}}}},
 'GET /api/v1/pages/': {'200': {'pages': {'summary': 'Published pages',
                                          'value': {'status': 'success',
                                                    'message': 'Pages retrieved.',
                                                    'data': [{'slug': 'about',
                                                              'title': 'About Express Tradecom',
                                                              'subtitle': 'Electrical solutions for a '
                                                                          'brighter tomorrow',
                                                              'hero_image': None,
                                                              'body': '<h2>Who we are</h2><p>Express '
                                                                      'Tradecom supplies lighting and '
                                                                      'electricals.</p>',
                                                              'redirect_url': '',
                                                              'seo_title': 'About us',
                                                              'seo_description': 'About Express Tradecom'},
                                                             {'slug': 'ambiance',
                                                              'title': 'Ambiance',
                                                              'subtitle': 'Premium lighting for beautiful '
                                                                          'spaces',
                                                              'hero_image': None,
                                                              'body': '<p>Premium decorative lighting.</p>',
                                                              'redirect_url': '',
                                                              'seo_title': '',
                                                              'seo_description': ''}]}}}},
 'GET /api/v1/pages/{slug}/': {'200': {'page': {'summary': 'One page (About, Ambiance, ...)',
                                                'value': {'status': 'success',
                                                          'message': 'Page retrieved.',
                                                          'data': {'slug': 'about',
                                                                   'title': 'About Express Tradecom',
                                                                   'subtitle': 'Electrical solutions for a '
                                                                               'brighter tomorrow',
                                                                   'hero_image': None,
                                                                   'body': '<h2>Who we are</h2><p>Express '
                                                                           'Tradecom supplies lighting and '
                                                                           'electricals.</p>',
                                                                   'redirect_url': '',
                                                                   'seo_title': 'About us',
                                                                   'seo_description': 'About Express '
                                                                                      'Tradecom'}}}},
                               '404': {'not_found': {'summary': 'Unknown or unpublished page',
                                                     'value': {'status': 'error',
                                                               'message': 'No Page matches the given query.',
                                                               'errors': None}}}},
 'GET /api/v1/testimonials/': {'200': {'testimonials': {'summary': 'Active testimonials',
                                                        'value': {'status': 'success',
                                                                  'message': 'Testimonials retrieved.',
                                                                  'data': [{'id': 2,
                                                                            'author': 'Asha Rao',
                                                                            'company': 'Rao Interiors',
                                                                            'designation': 'Founder',
                                                                            'text': 'Reliable quality and '
                                                                                    'quick delivery.'}]}}}},
 'GET /api/v1/site-settings/': {'200': {'site_settings': {'summary': 'Contact details and links for the '
                                                                     'floating WhatsApp button and email',
                                                          'value': {'status': 'success',
                                                                    'message': 'Site settings retrieved.',
                                                                    'data': {'whatsapp_number': '919876543210',
                                                                             'whatsapp_url': 'https://wa.me/919876543210?text=Hello%2C%20I%20would%20like%20to%20know%20more%20about%20your%20products.',
                                                                             'contact_email': 'sales@expresstradecom.in',
                                                                             'mailto_url': 'mailto:sales@expresstradecom.in',
                                                                             'contact_phone': '+91 98765 '
                                                                                              '43210',
                                                                             'address': '12 Market Road, '
                                                                                        'Raipur',
                                                                             'ambiance_url': '/ambiance',
                                                                             'ga4_measurement_id': 'G-XXXXXXXXXX'}}}}},
 'GET /api/v1/visitor-types/': {'200': {'visitor_types': {'summary': 'Options for the visitor-type selector',
                                                          'value': {'status': 'success',
                                                                    'message': 'Visitor types retrieved.',
                                                                    'data': [{'value': 'consumer', 'label': 'Consumer'}, {'value': 'consultant', 'label': 'Consultant'}, {'value': 'retailer', 'label': 'Retailer'}, {'value': 'project_partner', 'label': 'Project Partner'}, {'value': 'industrial_partner', 'label': 'Industrial Partner'}]}}}},
 'POST /api/v1/enquiries/product/': {'201': {'phone_or_email': {'summary': 'Enquiry saved (preferred contact '
                                                                           'call/email, or Meet with a time)',
                                                                'value': {'status': 'success',
                                                                          'message': 'Thank you. Your '
                                                                                     'enquiry has been '
                                                                                     'received and our team '
                                                                                     'will get back to you.',
                                                                          'data': None}},
                                             'google_meet_live': {'summary': 'Google Meet, no time chosen: '
                                                                             'the page should watch for the '
                                                                             'link',
                                                                  'value': {'status': 'success',
                                                                            'message': 'Thank you. Your '
                                                                                       'enquiry has been '
                                                                                       'received and our '
                                                                                       'team will get back '
                                                                                       'to you.',
                                                                            'data': {'meeting': {'token': 'qB1W9nh3lkN3DTL4lcf9JHA3ENitSDEG-pgmRJcNk2o',
                                                                                                 'state': 'waiting',
                                                                                                 'poll_url': '/api/v1/meetings/qB1W9nh3lkN3DTL4lcf9JHA3ENitSDEG-pgmRJcNk2o/status/',
                                                                                                 'poll_after_seconds': 3,
                                                                                                 'wait_seconds': 300}}}}},
                                     '400': {'validation_errors': {'summary': 'Field errors',
                                                                   'value': {'status': 'error',
                                                                             'message': 'Please correct the '
                                                                                        'highlighted fields.',
                                                                             'errors': {'product': ['Object '
                                                                                                    'with '
                                                                                                    'slug=nope '
                                                                                                    'does '
                                                                                                    'not '
                                                                                                    'exist.'],
                                                                                        'name': ['This field '
                                                                                                 'may not be '
                                                                                                 'blank.'],
                                                                                        'email': ['Enter a '
                                                                                                  'valid '
                                                                                                  'email '
                                                                                                  'address.'],
                                                                                        'phone': ['Enter a '
                                                                                                  'valid '
                                                                                                  'phone / '
                                                                                                  'WhatsApp '
                                                                                                  'number '
                                                                                                  '(digits, '
                                                                                                  'optional '
                                                                                                  '+).'],
                                                                                        'preferred_contact': ['"pigeon" '
                                                                                                              'is '
                                                                                                              'not '
                                                                                                              'a '
                                                                                                              'valid '
                                                                                                              'choice.'],
                                                                                        'callback_at': ['Preferred '
                                                                                                        'callback '
                                                                                                        'time '
                                                                                                        'must '
                                                                                                        'be '
                                                                                                        'in '
                                                                                                        'the '
                                                                                                        'future.']}}}},
                                     '429': {'throttled': {'summary': 'Too many submissions',
                                                           'value': {'status': 'error',
                                                                     'message': 'Request was throttled. '
                                                                                'Expected available in 3600 '
                                                                                'seconds.',
                                                                     'errors': None}}}},
 'POST /api/v1/enquiries/contact/': {'201': {'saved': {'summary': 'Message received',
                                                       'value': {'status': 'success',
                                                                 'message': 'Thank you. Your enquiry has '
                                                                            'been received and our team will '
                                                                            'get back to you.',
                                                                 'data': None}}},
                                     '400': {'validation_errors': {'summary': 'Field errors',
                                                                   'value': {'status': 'error',
                                                                             'message': 'Please correct the '
                                                                                        'highlighted fields.',
                                                                             'errors': {'name': ['This field '
                                                                                                 'may not be '
                                                                                                 'blank.'],
                                                                                        'email': ['Enter a '
                                                                                                  'valid '
                                                                                                  'email '
                                                                                                  'address.'],
                                                                                        'message': ['This '
                                                                                                    'field '
                                                                                                    'is '
                                                                                                    'required.']}}}},
                                     '429': {'throttled': {'summary': 'Too many submissions',
                                                           'value': {'status': 'error',
                                                                     'message': 'Request was throttled. '
                                                                                'Expected available in 3600 '
                                                                                'seconds.',
                                                                     'errors': None}}}},
 'POST /api/v1/meetings/instant/': {'201': {'live_meeting': {'summary': 'Request saved; watch for the Meet '
                                                                        'link',
                                                             'value': {'status': 'success',
                                                                       'message': 'Thank you. Our team has '
                                                                                  'been notified and will '
                                                                                  'send you a Google Meet '
                                                                                  'link shortly.',
                                                                       'data': {'meeting': {'token': 'qB1W9nh3lkN3DTL4lcf9JHA3ENitSDEG-pgmRJcNk2o',
                                                                                            'state': 'waiting',
                                                                                            'poll_url': '/api/v1/meetings/qB1W9nh3lkN3DTL4lcf9JHA3ENitSDEG-pgmRJcNk2o/status/',
                                                                                            'poll_after_seconds': 3,
                                                                                            'wait_seconds': 300}}}}},
                                    '400': {'validation_errors': {'summary': 'Field errors',
                                                                  'value': {'status': 'error',
                                                                            'message': 'Please correct the '
                                                                                       'highlighted fields.',
                                                                            'errors': {'name': ['This field '
                                                                                                'may not be '
                                                                                                'blank.'],
                                                                                       'email': ['Enter a '
                                                                                                 'valid '
                                                                                                 'email '
                                                                                                 'address.'],
                                                                                       'phone': ['Enter a '
                                                                                                 'valid '
                                                                                                 'phone / '
                                                                                                 'WhatsApp '
                                                                                                 'number '
                                                                                                 '(digits, '
                                                                                                 'optional '
                                                                                                 '+).']}}}},
                                    '429': {'throttled': {'summary': 'Too many submissions',
                                                          'value': {'status': 'error',
                                                                    'message': 'Request was throttled. '
                                                                               'Expected available in 3600 '
                                                                               'seconds.',
                                                                    'errors': None}}}},
 'POST /api/v1/meetings/scheduled/': {'201': {'saved': {'summary': 'Request saved; the team will confirm',
                                                        'value': {'status': 'success',
                                                                  'message': 'Thank you. We have received '
                                                                             'your meeting request and will '
                                                                             'send the Google Meet link by '
                                                                             'email or WhatsApp.',
                                                                  'data': None}}},
                                      '400': {'validation_errors': {'summary': 'Field errors',
                                                                    'value': {'status': 'error',
                                                                              'message': 'Please correct the '
                                                                                         'highlighted '
                                                                                         'fields.',
                                                                              'errors': {'preferred_at': ['Preferred '
                                                                                                          'time '
                                                                                                          'must '
                                                                                                          'be '
                                                                                                          'in '
                                                                                                          'the '
                                                                                                          'future.']}}}},
                                      '429': {'throttled': {'summary': 'Too many submissions',
                                                            'value': {'status': 'error',
                                                                      'message': 'Request was throttled. '
                                                                                 'Expected available in 3600 '
                                                                                 'seconds.',
                                                                      'errors': None}}}},
 'GET /api/v1/meetings/{token}/status/': {'200': {'waiting': {'summary': 'Staff have not provided the link '
                                                                         'yet',
                                                              'value': {'status': 'success',
                                                                        'message': 'Waiting for the Meet '
                                                                                   'link.',
                                                                        'data': {'state': 'waiting',
                                                                                 'elapsed_seconds': 0,
                                                                                 'wait_seconds': 300}}},
                                                  'ready': {'summary': 'The link is ready: show the Join '
                                                                       'button',
                                                            'value': {'status': 'success',
                                                                      'message': 'Your Google Meet link is '
                                                                                 'ready.',
                                                                      'data': {'state': 'ready',
                                                                               'meet_link': 'https://meet.google.com/abc-defg-hij'}}},
                                                  'delayed': {'summary': 'Waited longer than expected: the '
                                                                         'link will also be emailed',
                                                              'value': {'status': 'success',
                                                                        'message': 'Our team will email you '
                                                                                   'the link shortly.',
                                                                        'data': {'state': 'delayed'}}},
                                                  'closed': {'summary': 'The request ended or expired',
                                                             'value': {'status': 'success',
                                                                       'message': 'This meeting request has '
                                                                                  'ended.',
                                                                       'data': {'state': 'closed'}}}},
                                          '404': {'not_found': {'summary': 'Unknown token',
                                                                'value': {'status': 'error',
                                                                          'message': 'Not found.',
                                                                          'errors': None}}},
                                          '429': {'throttled': {'summary': 'Polling too fast',
                                                                'value': {'status': 'error',
                                                                          'message': 'Request was throttled. '
                                                                                     'Expected available in '
                                                                                     '3600 seconds.',
                                                                          'errors': None}}}},
 'POST /api/v1/careers/apply/': {'201': {'saved': {'summary': 'Application received',
                                                   'value': {'status': 'success',
                                                             'message': 'Thank you. Your application has '
                                                                        'been received.',
                                                             'data': None}}},
                                 '400': {'validation_errors': {'summary': 'Field errors, e.g. a resume that '
                                                                          'is not a PDF, DOC, DOCX or image',
                                                               'value': {'status': 'error',
                                                                         'message': 'Please correct the '
                                                                                    'highlighted fields.',
                                                                         'errors': {'resume': ['Resume must '
                                                                                               'be a PDF, '
                                                                                               'DOC, DOCX or '
                                                                                               'image (JPG, '
                                                                                               'PNG, WEBP) '
                                                                                               'file.']}}}},
                                 '429': {'throttled': {'summary': 'Too many submissions',
                                                       'value': {'status': 'error',
                                                                 'message': 'Request was throttled. Expected '
                                                                            'available in 3600 seconds.',
                                                                 'errors': None}}}},
 'POST /api/v1/newsletter/subscribe/': {'202': {'accepted': {'summary': 'Confirmation email requested (same '
                                                                        'answer for new and existing '
                                                                        'addresses)',
                                                             'value': {'status': 'success',
                                                                       'message': 'Thank you. If this '
                                                                                  'address can be '
                                                                                  'subscribed, we have sent '
                                                                                  'a confirmation email. '
                                                                                  'Please click the link in '
                                                                                  'it to finish.',
                                                                       'data': None}}},
                                        '400': {'validation_errors': {'summary': 'Field errors',
                                                                      'value': {'status': 'error',
                                                                                'message': 'Please correct '
                                                                                           'the highlighted '
                                                                                           'fields.',
                                                                                'errors': {'email': ['Enter '
                                                                                                     'a '
                                                                                                     'valid '
                                                                                                     'email '
                                                                                                     'address.'],
                                                                                           'consent': ['This '
                                                                                                       'field '
                                                                                                       'is '
                                                                                                       'required.']}}}},
                                        '429': {'throttled': {'summary': 'Too many submissions',
                                                              'value': {'status': 'error',
                                                                        'message': 'Request was throttled. '
                                                                                   'Expected available in '
                                                                                   '3600 seconds.',
                                                                        'errors': None}}}},
 'POST /api/v1/newsletter/confirm/{token}/': {'200': {'confirmed': {'summary': 'Subscription confirmed',
                                                                    'value': {'status': 'success',
                                                                              'message': 'Your subscription '
                                                                                         'is confirmed. '
                                                                                         'Thank you!',
                                                                              'data': None}}},
                                              '404': {'not_found': {'summary': 'Invalid or expired link',
                                                                    'value': {'status': 'error',
                                                                              'message': 'This link is '
                                                                                         'invalid or has '
                                                                                         'expired.',
                                                                              'errors': None}}}},
 'POST /api/v1/newsletter/unsubscribe/{token}/': {'200': {'unsubscribed': {'summary': 'Unsubscribed',
                                                                           'value': {'status': 'success',
                                                                                     'message': 'You have '
                                                                                                'been '
                                                                                                'unsubscribed '
                                                                                                'and will no '
                                                                                                'longer '
                                                                                                'receive our '
                                                                                                'emails.',
                                                                                     'data': None}}},
                                                  '404': {'not_found': {'summary': 'Invalid or expired link',
                                                                        'value': {'status': 'error',
                                                                                  'message': 'This link is '
                                                                                             'invalid or has '
                                                                                             'expired.',
                                                                                  'errors': None}}}},
 'GET /api/v1/banners/{id}/': {'200': {'banner': {'summary': 'One banner',
                                                  'value': {'status': 'success',
                                                            'message': 'Banner retrieved.',
                                                            'data': {'id': 2,
                                                                     'title': 'Modern Solutions for Brighter '
                                                                              'Spaces',
                                                                     'subtitle': 'Lighting, fans and home '
                                                                                 'automation',
                                                                     'image_desktop': 'https://api.example.com/media/banners/photo.webp',
                                                                     'image_mobile': 'https://api.example.com/media/banners/photo.webp',
                                                                     'alt': 'Modern living room with pendant '
                                                                            'lights',
                                                                     'button_label': 'Explore Products',
                                                                     'link_url': '/products',
                                                                     'is_ambiance': False}}}}},
 'GET /api/v1/testimonials/{id}/': {'200': {'testimonial': {'summary': 'One testimonial',
                                                            'value': {'status': 'success',
                                                                      'message': 'Testimonial retrieved.',
                                                                      'data': {'id': 2,
                                                                               'author': 'Asha Rao',
                                                                               'company': 'Rao Interiors',
                                                                               'designation': 'Founder',
                                                                               'text': 'Reliable quality and '
                                                                                       'quick delivery.'}}}}}}


_BRAND = {'id': 1, 'name': 'Usha', 'slug': 'usha', 'logo': 'https://api.example.com/media/brands/usha.webp',
          'image': 'https://api.example.com/media/brands/usha-range.webp', 'description': '<p>Home appliances</p>'}
EXAMPLES['GET /api/v1/brands/'] = {'200': {'brands': {
    'summary': 'Active brands, A to Z (use the slug as ?brand= on /products/)',
    'value': {'status': 'success', 'message': 'Brands retrieved.', 'data': [_BRAND]}}}}
EXAMPLES['GET /api/v1/brands/{slug}/'] = {
    '200': {'brand': {'summary': 'One brand',
                      'value': {'status': 'success', 'message': 'Brand retrieved.', 'data': _BRAND}}},
    '404': {'not_found': {'summary': 'Unknown or inactive brand',
                          'value': {'status': 'error', 'message': 'No Brand matches the given query.',
                                    'errors': None}}}}
